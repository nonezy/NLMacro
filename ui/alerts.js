function discordSettings({preview, head, hint, box, btn, check, secret, ext, stage}) {
  const {values, text, flag} = ext;
  const details = (id, title, body) =>
    '<details data-fold="discord-' + id + '"><summary>' + title + '</summary>' + body + '</details>';
  return head("Discord") +
    preview("Доставка сразу в два вебхука проверена локально. Отправь тест в каждый канал Discord.",
            "Dual webhook delivery was tested locally. Send a test to each Discord channel.",
            '[data-secret="1"], [data-season=second_webhook_link]') +
    box(check("Отправлять в Discord") +
        secret(0, text("Основной вебхук", "Primary webhook")) +
        secret(1, text("Второй вебхук (необязательно)", "Second webhook (optional)")) +
        secret(2, text("Ссылка на приватный сервер", "Private server link")) +
        flag("second_webhook_link", text("Добавлять ссылку на приватный сервер во второй вебхук",
          "Include the private server link in the second webhook"),
          text("При смене второго адреса отправка ссылки на него отключается", "Changing the second URL turns off link sharing for that webhook"))) +
    hint(text("Оба вебхука получают выбранные события. Основной передаёт ссылку на сервер при появлении торговца и в начале известного биома. Второй отправляет ссылку только с твоего разрешения.",
              "Both webhooks receive the events you select. The primary includes the server link when a merchant arrives or a known biome starts. The second shares the link only with your permission.")) +
    ("notify_times" in values ? details("options", text("Дополнительные уведомления", "Additional notifications"),
      box(flag("notify_times", text("Добавлять время к сообщениям", "Include timing in messages"),
          text("Для биомов и торговцев покажем время обнаружения и длительность сеанса. В конце биома добавим, сколько его наблюдали.",
               "Biome and merchant alerts show when the event was observed and the session length. Biome endings also show the observed duration.")) +
        flag("notify_unknown", text("Сообщать о неизвестных биомах", "Report unrecognized biomes"),
          text("Если названия нет в списке, отправим UNKNOWN без ссылки. Включи «Начало биома».",
               "An unrecognized name appears as UNKNOWN, without a link. Enable Biome starts.")) +
        flag("local_biome_images", text("Прикреплять картинки биомов с диска", "Attach local biome images"),
          text("Для события «Начало биома» положи PNG в папку ~/.local/share/nlmacro/biomes. Имя файла должно совпадать с биомом, например SNOWY.png.",
               "For biome start alerts, put PNG files in ~/.local/share/nlmacro/biomes. Name each file after its biome, for example SNOWY.png.")) +
        flag("notify_connection", text("Сообщать о паузах и сбоях Auto Rejoin", "Report Auto Rejoin delays and failures")))) : "") +
    (stage >= 6 ? '<div class="tools">' +
      btn("remote-control", text("Управление с телефона", "Phone control")) + "</div>" : "");
}
