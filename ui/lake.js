// A 480 × 156 landscape for the right edge of the overnight fishing banner.
function lakeArt() {
  const stars = [
    [54, 41], [84, 19], [125, 35], [157, 15], [168, 43], [193, 26],
    [202, 44], [211, 38], [224, 10], [237, 49], [245, 23], [261, 9],
    [295, 15], [303, 42], [322, 20], [333, 52], [350, 8], [361, 37],
    [381, 18], [393, 40], [405, 13], [427, 26], [446, 11], [466, 44],
  ];
  // Each pair gives the trunk base and height. Shrink the far shore toward the pass.
  const pines = (color, trees) => `<g fill="${color}">${trees.map(([x, y, h]) =>
    `<use href="#lake-pine" transform="translate(${x} ${y}) scale(${h / 36})"/>`).join("")}</g>`;

  return `<svg xmlns="http://www.w3.org/2000/svg" aria-hidden="true" focusable="false"
    viewBox="0 0 480 156" preserveAspectRatio="xMaxYMid slice">
    <defs>
      <linearGradient id="lake-sky" x2="0" y2="1">
        <stop stop-color="#292550"/><stop offset=".48" stop-color="#6966b8"/>
        <stop offset=".78" stop-color="#b297e3"/><stop offset="1" stop-color="#f8b8cf"/>
      </linearGradient>
      <linearGradient id="lake-water" x2="0" y2="1">
        <stop stop-color="#fac7dc"/><stop offset=".19" stop-color="#b19ae2"/>
        <stop offset=".66" stop-color="#746ab7"/><stop offset="1" stop-color="#4c4a8f"/>
      </linearGradient>
      <radialGradient id="lake-halo">
        <stop stop-color="#ffe9fd" stop-opacity=".46"/>
        <stop offset=".45" stop-color="#b8b2ff" stop-opacity=".18"/>
        <stop offset="1" stop-color="#ada7fe" stop-opacity="0"/>
      </radialGradient>
      <path id="lake-pine" d="M0 -36L-3.5 -26L-1.6 -27L-6 -19L-3.4 -20L-8 -12L-4.3 -13.6L-10 -4L-1.3 -6.3L-1 0H1L1.3 -6.3L9 -4L4.6 -12L7 -11L3 -19L5.5 -18L1.7 -26L3.2 -25Z"/>
      <path id="lake-star" d="M0 -3.2Q.35 -.3 2.7 0Q.35 .3 0 3.2Q-.35 .3 -2.7 0Q-.35 -.3 0 -3.2" fill="#ffefdb"/>
    </defs>

    <path fill="url(#lake-sky)" d="M0 0H480V99H0Z"/>
    <circle cx="278" cy="33" r="73" fill="url(#lake-halo)"/>
    <g fill="#e1ddff">
      ${stars.map(([x, y], i) => `<circle cx="${x}" cy="${y}" r="${[.8,.55,1,.6][i%4]}"/>`).join("")}
    </g>
    <use href="#lake-star" x="185" y="12"/><use href="#lake-star" x="228" y="31"/>
    <use href="#lake-star" x="314" y="31"/><use href="#lake-star" x="367" y="22"/>
    <path fill="#fff5df" d="M282 16a17 17 0 1 0 12 27a17.5 17.5 0 0 1 -12 -27"/>
    <path fill="#f3c9fc" opacity=".36" d="M152 53l44 -3l22 4h-72zM302 59l37 -5l28 3zM214 66l41 -4l13 3z"/>
    <path fill="#ffd7ed" opacity=".52" d="M259 76l55 -6l40 3zM136 66l71 -6l20 3z"/>

    <!-- Alpine ridges meet in the sunlit pass. -->
    <path fill="#9781c5" d="M125 97L180 61L212 73L231 57L246 68L254 67L281 84L315 67L332 76L376 48L413 77V99Z"/>
    <path fill="#e2bbeb" d="M214 73L231 57L246 68L238 66L234 63L229 66L230 61ZM298 76L315 67L330 75L320 73L315 69Z"/>
    <path fill="#655ba8" d="M0 66L139 54L171 68L197 43L218 64L226 66L241 78L249 77L283 95L305 85L317 84L341 67L355 68L382 44L407 60L454 40H480V98H0Z"/>
    <path fill="#998adc" d="M197 43L218 64L226 66L241 78L211 67L206 60L201 62L199 54L189 56ZM382 44L374 61L369 59L355 68L364 59ZM382 44L399 60L386 56Z"/>
    <path fill="#484582" d="M0 52L154 81L174 62L200 74L205 72L239 88L269 97L314 92L351 80L371 79L407 59L451 77L480 55V99H0Z"/>
    <path fill="#35346a" d="M0 53L146 69L178 84L201 83L247 98H0ZM480 54L404 76L377 87L344 90L316 98H480Z"/>
    ${pines("#35346a", [
      [163,85,31],[176,87,15],[193,92,25],[207,91,16],[215,94,12],[221,95,12],[233,97,8],
      [333,97,9],[340,97,14],[346,96,10],[355,94,15],[364,91,8],[397,87,24],[408,88,31],[420,84,19],
    ])}

    <path fill="url(#lake-water)" d="M0 98H480V156H0Z"/>
    <path fill="#595498" opacity=".6" d="M0 98H247L210 103L235 105L190 111L227 113L199 116L217 120L123 139H0ZM480 98H316L369 102L344 105L381 109L366 114L438 136H480Z"/>
    <ellipse cx="278" cy="123" rx="54" ry="48" fill="url(#lake-halo)"/>
    <g fill="none" stroke-linecap="round">
      <path stroke="#fff2db" stroke-width="1.6" d="M270 100H285M277 103H290M267 106H283M282 109H288M271 111H282M275 115H294M265 119H278M285 122H289M268 126H284M280 132H295M257 136H264M270 138H278M278 146H291"/>
      <path stroke="#ebccf9" opacity=".8" d="M236 102H262M296 101H307M291 106H311M252 110H269M220 118H239M254 123H263M309 128H327M296 133H301M238 142H264M334 112H353M203 131H216"/>
      <path stroke="#3b376e" opacity=".65" d="M216 126H244M190 139H223M245 150H274M309 144H351M343 134H358M320 122H338M207 109H231"/>
    </g>
    <path fill="#24264f" d="M0 71L119 85L149 91L180 93L203 100H181L192 104H0ZM392 99L435 89L480 76V102Z"/>
    ${pines("#24264f", [
      [120,97,45],[132,98,68],[145,97,39],[155,98,45],[167,100,25],[174,100,21],[181,100,12],
      [414,96,28],[424,95,51],[435,95,34],[442,94,65],[461,93,78],[479,92,42],
    ])}
    <path fill="#10152f" d="M0 76L140 106L164 113L184 115L204 128L162 133L193 136L220 156H0ZM426 124L480 102V156H384L396 146L424 142L414 137Z"/>
    ${pines("#10152f", [[88,109,91],[119,116,73],[152,119,38],[166,119,25],[437,127,41],[461,117,96],[478,120,71]])}

    <!-- The line, float and its ripples. -->
    <path fill="none" stroke="#181831" stroke-width=".8" d="M308 71Q304 89 305 117"/>
    <path fill="none" stroke="#171832" stroke-width="1.65" stroke-linecap="round" d="M308 71Q336 70 365 105"/>
    <path stroke="#edc9e7" fill="none" d="M301 116C289 117 310 120 311 116M295 119Q301 122 313 120"/>
    <circle cx="305" cy="116" r="1.9" fill="#fc916e"/>
    <path stroke="#4d345c" stroke-width="1.2" d="M303 117H307"/>

    <!-- A few planks, their reflection and the angler on the end. -->
    <path fill="#322f65" d="M350 122H430V140L371 137L397 134L354 132L370 130Z" opacity=".7"/>
    <path fill="#131733" d="M355 116L369 111H460V123H355ZM364 120H371V138H364ZM392 120H399V142H392ZM419 120H427V137H419Z"/>
    <path stroke="#34305d" stroke-width="2" d="M365 123V135M393 123V139M355 117H446"/>
    <path fill="#151732" d="M357 107L364 105L371 99L371 95Q367 94 368 88L381 86L379 96L385 101L389 112Q391 119 380 118L366 115L361 125L350 125L355 121ZM360 87L369 84Q373 74 381 82L384 88L389 90Z"/>
    <path fill="#1e2043" d="M379 96Q369 97 366 102L362 101L359 105L368 109L376 103L382 112L388 111L384 100Z"/>
    <path fill="#cab3ed" d="M360 87L368 84L372 80L369 85ZM379 96L371 98L366 103L362 102L366 101L370 97Z"/>
    <path fill="#10142f" d="M409 156L424 143L443 140L458 129L480 126V156ZM316 156L339 147L364 145L372 149L387 147L399 156Z"/>
  </svg>`;
}

// A quieter skyline for the session view. The illustration stays mounted when the biome changes.
function forestArt() {
  const pines = (color, trees) => trees.map(([x, y, h]) =>
    `<use href="#ridge-fir" fill="${color}" transform="translate(${x} ${y}) scale(${h / 40})"/>`).join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" aria-hidden="true" focusable="false"
    viewBox="0 0 480 156" preserveAspectRatio="xMaxYMid slice">
    <defs>
      <linearGradient id="ridge-dusk" x2="0" y2="1">
        <stop stop-color="#343564"/><stop offset=".54" stop-color="#8581c9"/>
        <stop offset=".78" stop-color="#e7b6d2"/>
      </linearGradient>
      <path id="ridge-fir" d="M0 -40L-5 -24L-2 -25L-8 -13L-4 -14L-11 -2L-1 -4V0H1V-4L11 -2L4 -14L8 -13L2 -25L5 -24Z"/>
    </defs>
    <path fill="url(#ridge-dusk)" d="M0 0H480V156H0Z"/>
    <circle cx="330" cy="59" r="22" fill="#fff1df"/>
    <g fill="#e4dcff">
      <circle cx="232" cy="44" r="1"/><circle cx="268" cy="20" r="1.2"/>
      <circle cx="375" cy="29" r="1"/><circle cx="411" cy="46" r=".9"/>
      <path d="M298 31l1 3 3 1-3 1-1 3-1-3-3-1 3-1Z"/>
    </g>
    <path fill="#ddd0f1" opacity=".64" d="M183 64l56-3 20 3ZM347 67l42-3 15 3Z"/>
    <path fill="#7169a8" d="M0 101L152 82L189 88L263 57L288 74L302 71L345 93L406 66L480 90V156H0Z"/>
    <path fill="#aaa0d5" d="M208 80L263 57L251 72L246 69Z"/>
    <path fill="#4a487d" d="M0 90L142 57L219 96L252 88L316 111L361 98L398 85L431 92L480 68V156H0Z"/>
    <path fill="#303259" d="M0 79L174 72L222 94L269 115L310 123L349 116L401 110L480 74V156H0Z"/>
    ${pines("#303259", [[181,88,45],[204,94,34],[219,102,25],[235,107,34],[256,115,16],
      [354,121,15],[363,120,27],[382,116,22],[392,113,36],[410,110,29],[428,108,49]])}
    <path fill="#191d39" d="M0 81L137 84L194 104L226 113L263 133L329 147L378 136L409 119L480 99V156H0Z"/>
    ${pines("#191d39", [[146,94,70],[177,108,47],[192,109,60],[213,119,33],[233,125,23],
      [386,139,17],[402,129,38],[418,127,66],[440,118,92],[461,113,57],[478,119,78]])}
  </svg>`;
}
