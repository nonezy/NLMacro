"""Desktop scenario editor. All validation and execution stay on the Tk thread."""
from dataclasses import asdict

import desktop_config as config
import scenario_steps as recipes
from scenario_steps import Step, text
import scenarios


def catalog():
    """Only gameplay snapshots cross the editor bridge, never connection settings."""
    options = []
    presets = scenarios.editor_options()
    source = presets[0][1]
    actions = [("timed", name, profile) for name, profile in presets]
    actions.extend((key, recipes.action_name(key), source) for key in recipes.ACTIONS)
    for action, name, profile in actions:
        if (action == "board" or profile["quest_board"]) and not config.quest_kinds(profile):
            continue
        safe = Step(name, 1, profile, action).checked().profile
        options.append(dict(name=name, action=action, profile=safe))
    board = bool(config.quest_kinds(source))
    data = dict(options=options, named=recipes.NAMED, template=asdict(recipes.overnight(source, include_board=board)))
    if not board:
        data["templateError"] = text(
            "Шаблон без проверки доски. Чтобы добавить её, выбери и сохрани типы заданий на вкладке «Квесты».",
            "The template skips the board. Select and save quest types on the Quests page to include it.")
    return data


class Studio:
    """One queue per controller, independent of which WebKit page is currently visible."""
    def __init__(self, owner, send):
        self.owner = owner
        self.send = send
        self.queue = None
        self.last = None

    @property
    def active(self):
        return self.queue is not None and self.queue.active

    def request(self, req):
        op = req.get("op")
        reply = dict(op=op, ok=False, recipes={}, options=[], named=recipes.NAMED, template=None)
        library = {}
        try:
            reply.update(catalog())
            library = recipes.read()
            if op == "save":
                overwrite = req.get("overwrite", False)
                if type(overwrite) is not bool:
                    raise ValueError
                recipe = recipes.decode(req.get("recipe"))
                name = recipes.save(req.get("name"), recipe, overwrite=overwrite)
                library[name] = recipe
                reply["name"] = name
            elif op == "delete":
                name = recipes.recipe_name(req.get("name"))
                recipes.delete(name)
                library.pop(name, None)
                reply["name"] = name
            elif op == "start":
                self.start(recipes.decode(req.get("recipe")))
            elif op != "open":
                raise ValueError
            reply["ok"] = True
        except FileExistsError:
            reply.update(conflict=True, error=text("Сценарий с таким названием уже есть.",
                                                   "A scenario with this name already exists."))
        except (ValueError, KeyError, TypeError, RuntimeError, OSError) as exc:
            reply["error"] = str(exc) if isinstance(exc, ValueError) and str(exc) else text(
                "Проверь параметры сценария и доступ к файлам.", "Check the scenario settings and file access.")
        reply["recipes"] = {name: asdict(recipe) for name, recipe in library.items()}
        self.send(studio=reply)
        if op == "start" and reply["ok"]:
            self.publish()

    def start(self, recipe):
        if self.owner.child is not None or self.active:
            raise ValueError(text("Сначала останови текущий сеанс.", "Stop the current session first."))
        queue = scenarios.Sequence(self.owner, recipe.steps, recipe.stop_time, daily_rewards=recipe.daily_rewards)
        queue.launch()
        self.queue = queue
        self.last = None

    def publish(self):
        queue = self.queue
        state = dict(active=queue.active, index=min(queue.index, len(queue.steps) - 1),
                     history=list(queue.history), message=queue.caption() if queue.active else queue.message)
        if state != self.last and not self.owner.closing:
            self.last = state
            self.send(scenarioRun=state)

    def poll(self):
        """Called on the Tk controller tick after draining Stop and close requests."""
        if not self.active:
            return
        queue = self.queue
        try:
            queue.advance()
        except (ValueError, RuntimeError, OSError) as exc:
            queue.cancel()
            queue.finish(str(exc) if isinstance(exc, ValueError) else text(
                "Не удалось запустить следующий этап.", "Could not start the next step."))
        self.publish()

    def abort(self):
        if self.active:
            self.queue.cancel()
            self.publish()
