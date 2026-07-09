(function () {
  function cloneOptions(select) {
    if (!select.dataset.allOptionsLoaded) {
      select._allOptions = Array.from(select.options).map(function (option) {
        return option.cloneNode(true);
      });
      select.dataset.allOptionsLoaded = '1';
    }
    return select._allOptions || [];
  }

  function setupCommunitySelect(form) {
    var parish = form.querySelector('select[name="parish"]');
    var community = form.querySelector('select[name="community_ref"]');
    if (!parish || !community) {
      return;
    }

    var originalOptions = cloneOptions(community);

    function filterOptions() {
      var selectedParish = parish.value;
      var selectedCommunity = community.value;
      community.innerHTML = '';

      originalOptions.forEach(function (option) {
        var optionParish = option.getAttribute('data-parish');
        var isPlaceholder = !option.value;
        if (isPlaceholder || (selectedParish && optionParish === selectedParish)) {
          community.appendChild(option.cloneNode(true));
        }
      });

      var stillAvailable = Array.from(community.options).some(function (option) {
        return option.value === selectedCommunity;
      });
      community.value = stillAvailable ? selectedCommunity : '';
      community.disabled = !selectedParish;
    }

    parish.addEventListener('change', filterOptions);
    filterOptions();
  }

  document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('form').forEach(setupCommunitySelect);
  });
})();
