import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from installer.clients import discover_clients


NIGHTCAP = "io.github.CoderDayton.nightcap"
SOBER = "org.vinegarhq.Sober"


def discover(*, flatpak=None, installed=None, foreign=None, paths=None):
    probes = {
        ("flatpak", "list", "--app", "--columns=application,version"): flatpak,
        ("pacman", "-Q"): installed,
        ("pacman", "-Qm"): foreign,
    }

    def run(command, **kwargs):
        data = probes[tuple(command)]
        if data is None:
            raise FileNotFoundError(command[0])
        if isinstance(data, Exception):
            raise data
        return subprocess.CompletedProcess(command, 0, stdout=data)

    with patch("installer.clients.subprocess.run", side_effect=run), \
            patch("installer.clients.shutil.which", side_effect=(paths or {}).get):
        return discover_clients()


class ClientDiscoveryTests(unittest.TestCase):
    def test_flatpak_probe_never_initializes_a_new_user_repository(self):
        with TemporaryDirectory() as home, patch.dict(os.environ, {"HOME": home}, clear=True):
            def run(command, **kwargs):
                if command[0] == "flatpak":
                    env = kwargs["env"]
                    self.assertNotEqual(env["XDG_CACHE_HOME"], str(Path.home() / ".cache"))
                    self.assertNotEqual(env["FLATPAK_USER_DIR"], str(Path.home() / ".local/share/flatpak"))
                    Path(env["FLATPAK_USER_DIR"]).mkdir(parents=True, exist_ok=True)
                return subprocess.CompletedProcess(command, 0, stdout="")

            with patch("installer.clients.subprocess.run", side_effect=run):
                discover_clients()
            self.assertFalse(list(Path(home).iterdir()))

    def test_existing_flatpak_installation_remains_visible(self):
        with TemporaryDirectory() as home, patch.dict(os.environ, {"HOME": home}, clear=True):
            for custom in (False, True):
                user = Path(home) / ("custom" if custom else ".local/share/flatpak")
                (user / "repo").mkdir(parents=True)
                (user / "repo/config").touch()
                if custom:
                    os.environ["FLATPAK_USER_DIR"] = str(user)
                with patch("installer.clients.subprocess.run") as run:
                    run.return_value.stdout = ""
                    discover_clients()
                    env = run.call_args_list[0].kwargs["env"]
                    self.assertEqual(env.get("FLATPAK_USER_DIR"), os.environ.get("FLATPAK_USER_DIR"))

    def test_nightcap_flatpak_and_aur_are_both_visible_without_alias_duplicates(self):
        clients = discover(flatpak=f"{NIGHTCAP}\t0.7.2\n",
                           installed="nightcap 0.7.2-1\n", foreign="nightcap 0.7.2-1\n",
                           paths={"mocktail": "/usr/bin/mocktail"})
        self.assertEqual(clients, [
            dict(name="Nightcap", source="flatpak", package=NIGHTCAP, version="0.7.2"),
            dict(name="Nightcap", source="foreign", package="nightcap", version="0.7.2-1"),
        ])

    def test_foreign_only_without_flatpak(self):
        for package in ("nightcap", "nightcap-bin", "nightcap-git", "mocktail-bin"):
            with self.subTest(package=package):
                row = f"{package} 1.0-1\n"
                self.assertEqual(discover(installed=row, foreign=row), [
                    dict(name=package.split("-")[0].title(), source="foreign",
                         package=package, version="1.0-1"),
                ])

    def test_repository_packages_are_not_assumed_to_be_aur(self):
        clients = discover(installed="mocktail 1\nsober-bin 2\n", foreign="sober-bin 2\n")
        self.assertEqual({c["package"]: c["source"] for c in clients},
                         {"mocktail": "pacman"})

    def test_retired_client_is_not_a_candidate_from_any_source(self):
        self.assertEqual(discover(flatpak=f"{SOBER}\t1.0\n", installed="sober-git 1\n",
                                  foreign="sober-git 1\n", paths={"sober": "/usr/bin/sober"}), [])

    def test_no_tools(self):
        self.assertEqual(discover(), [])

    def test_executable_only_without_pacman(self):
        clients = discover(paths={"mocktail": "/usr/local/bin/mocktail"})
        self.assertEqual(clients, [
            dict(name="Mocktail", source="native", package="/usr/local/bin/mocktail", version=""),
        ])

    def test_manual_installation_is_visible_even_with_pacman(self):
        clients = discover(installed="unrelated 1\n", paths={"nightcap": "/home/me/bin/nightcap"})
        self.assertEqual(clients, [
            dict(name="Nightcap", source="native", package="/home/me/bin/nightcap", version=""),
        ])

    def test_mixed_sources_keep_flatpak_package_and_manual_installations(self):
        clients = discover(flatpak=f"{NIGHTCAP}\t0.7\n", installed="sober-bin 1\n",
                           paths={"sober": "/usr/bin/sober", "mocktail": "/usr/local/bin/mocktail"})
        self.assertEqual({row["package"] for row in clients},
                         {NIGHTCAP, "/usr/local/bin/mocktail"})

    def test_nightcap_package_suffix_does_not_duplicate_mocktail_launcher(self):
        self.assertEqual(discover(installed="nightcap-bin 1\n",
                                  paths={"mocktail": "/usr/bin/mocktail"}), [
            dict(name="Nightcap", source="pacman", package="nightcap-bin", version="1"),
        ])

    def test_native_aliases_pointing_to_one_executable(self):
        with patch("installer.clients.realpath", return_value="/usr/bin/mocktail"):
            clients = discover(paths={"mocktail": "/usr/bin/mocktail", "nightcap": "/bin/nightcap"})
        self.assertEqual(clients, [
            dict(name="Nightcap", source="native", package="/bin/nightcap", version=""),
        ])

    def test_failures_do_not_hide_other_sources(self):
        timeout = subprocess.TimeoutExpired("pacman", 3)
        self.assertEqual(discover(flatpak=f"{NIGHTCAP}\t\n", installed=timeout), [
            dict(name="Nightcap", source="flatpak", package=NIGHTCAP, version=""),
        ])
        self.assertEqual(discover(flatpak=subprocess.CalledProcessError(1, "flatpak"),
                                  installed="nightcap 1\n", foreign=timeout), [
            dict(name="Nightcap", source="pacman", package="nightcap", version="1"),
        ])

    def test_no_substring_or_prefix_matches(self):
        clients = discover(flatpak=f"{NIGHTCAP}.Debug\t2\n{SOBER}.Locale\t1\n",
                           installed="nightcap-tools 1\nmocktail-vr-probe 1\nsober-theme 2\n",
                           foreign="mocktail-vr-probe 1\n")
        self.assertEqual(clients, [])
