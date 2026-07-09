(function () {
  var countries = [
    { code: "593", label: "Ecuador", flag: "🇪🇨" },
    { code: "57", label: "Colombia", flag: "🇨🇴" },
    { code: "51", label: "Peru", flag: "🇵🇪" },
    { code: "1", label: "Estados Unidos", flag: "🇺🇸" }
  ];

  function onlyDigits(value) {
    return String(value || "").replace(/\D/g, "");
  }

  function parsePhone(value) {
    var digits = onlyDigits(value);
    var selected = countries[0];
    var number = digits;
    for (var i = 0; i < countries.length; i += 1) {
      if (digits.indexOf(countries[i].code) === 0) {
        selected = countries[i];
        number = digits.slice(countries[i].code.length);
        break;
      }
    }
    if (digits.indexOf("0") === 0 && digits.length >= 9) {
      selected = countries[0];
      number = digits.replace(/^0+/, "");
    }
    return { country: selected.code, number: number };
  }

  function enhance(input) {
    if (input.dataset.phoneReady === "1") return;
    input.dataset.phoneReady = "1";

    var parsed = parsePhone(input.value);
    var wrapper = document.createElement("div");
    wrapper.className = "phone-country-control";

    var select = document.createElement("select");
    select.className = "phone-country-select";
    select.setAttribute("aria-label", "Pais");
    countries.forEach(function (country) {
      var option = document.createElement("option");
      option.value = country.code;
      option.textContent = country.flag + " +" + country.code;
      option.title = country.label;
      if (country.code === parsed.country) option.selected = true;
      select.appendChild(option);
    });

    var number = document.createElement("input");
    number.className = "phone-country-number";
    number.type = "tel";
    number.inputMode = "numeric";
    number.placeholder = "987654321";
    number.value = parsed.number;
    number.autocomplete = input.autocomplete || "tel";

    input.type = "hidden";
    input.insertAdjacentElement("afterend", wrapper);
    wrapper.appendChild(select);
    wrapper.appendChild(number);

    function sync() {
      var localNumber = onlyDigits(number.value).replace(/^0+/, "");
      input.value = localNumber ? "+" + select.value + localNumber : "";
    }

    select.addEventListener("change", sync);
    number.addEventListener("input", sync);
    sync();
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll(".js-phone-country").forEach(enhance);
  });
})();
