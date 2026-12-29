document.addEventListener("DOMContentLoaded", () => {
  const search = document.getElementById("id_search_address");
  if (!search) return;

  const selectedId = document.getElementById("id_selected_address_id");
  const externalId = document.getElementById("id_ext_address_id");
  const manualEntry = document.getElementById("id_manual_entry");
  const region = document.getElementById("id_region");
  const longitude = document.getElementById("id_longitude");
  const latitude = document.getElementById("id_latitude");
  const overwrite = document.getElementById("id_ext_address_overwrite");
  const regionValue = document.createElement("input");
  regionValue.type = "hidden";
  regionValue.name = region.name;
  region.after(regionValue);
  const wrapper = document.createElement("div");
  wrapper.className = "autocomplete-container";
  search.parentNode.insertBefore(wrapper, search);
  wrapper.appendChild(search);
  const error = document.createElement("div");
  error.setAttribute("role", "alert");
  error.className = "address-lookup-error";
  error.hidden = true;
  wrapper.appendChild(error);
  const fields = [
    "streetname", "housenumber", "floor", "door", "placename", "zipcode", "city",
  ];
  const editableFields = [...fields, "municipality"];
  const checkButton = document.createElement("button");
  checkButton.type = "button";
  checkButton.className = "button";
  checkButton.textContent = "Kontrollér adresse";
  manualEntry.closest(".form-row").appendChild(checkButton);
  let lookupRevision = 0;

  function updateEntryMode() {
    const manual = manualEntry.checked;
    editableFields.forEach((name) => {
      document.getElementById(`id_${name}`).readOnly = !manual;
    });
    region.disabled = !manual;
    regionValue.disabled = manual;
    regionValue.value = region.value;
    search.disabled = manual;
    checkButton.style.display = manual ? "" : "none";
    if (manual) {
      selectedId.value = "";
      wrapper.querySelector(".adressevaelger-suggestions")?.remove();
    }
  }

  manualEntry.addEventListener("change", () => {
    lookupRevision += 1;
    updateEntryMode();
  });
  updateEntryMode();

  checkButton.addEventListener("click", async () => {
    const values = new URLSearchParams();
    fields.forEach((name) => {
      values.set(name, document.getElementById(`id_${name}`).value);
    });
    const revision = lookupRevision;
    checkButton.disabled = true;
    try {
      const response = await fetch(search.dataset.manualLookupUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
          "X-CSRFToken": manualEntry.form.querySelector("[name=csrfmiddlewaretoken]").value,
        },
        body: values,
      });
      if (!response.headers.get("content-type")?.includes("application/json")) {
        throw new Error(`Serveren afviste opslaget (HTTP ${response.status}).`);
      }
      const result = await response.json();
      if (!response.ok) throw new Error(result.error);
      if (!manualEntry.checked || lookupRevision !== revision) {
        throw new Error("Adressefelterne blev ændret under opslaget. Kontrollér igen.");
      }
      const missingRegion = !result.address.municipality_name || !result.address.region;
      const message = `Adressevask OK:\n${result.label}\nNøjagtighed: ${result.accuracy}` +
        (missingRegion ? "\nKommune eller region blev ikke fundet og ændres ikke." : "") +
        "\n\nVil du bruge adressen? Adressefelterne låses igen.";
      if (!window.confirm(message)) return;

      fields.forEach((name) => {
        document.getElementById(`id_${name}`).value = result.address[name];
      });
      if (result.address.municipality_name) {
        document.getElementById("id_municipality").value = result.address.municipality_name;
      }
      if (result.address.region) region.value = result.address.region;
      if (!overwrite.checked) {
        longitude.value = result.address.longitude == null
          ? "" : result.address.longitude.toFixed(6);
        latitude.value = result.address.latitude == null
          ? "" : result.address.latitude.toFixed(6);
      }
      manualEntry.checked = false;
      updateEntryMode();
      search.value = result.label;
      selectedId.value = result.address.id_lokalid;
      externalId.value = result.address.id_lokalid;
      document.getElementById("id_ext_address_accuracy").value = result.accuracy;
      error.hidden = true;
    } catch (err) {
      window.alert(`Adresseopslag fejlede: ${err.message}`);
    } finally {
      checkButton.disabled = false;
    }
  });

  adressevaelger.adressevaelger(search, {
    token: search.dataset.token,
    select: async ({ adresse }) => {
      if (manualEntry.checked) return;
      const house = adresse.husnummer;
      const values = {
        streetname: house.vejnavn,
        housenumber: house.husnummertekst,
        floor: adresse.etagebetegnelse || "",
        door: adresse.doerbetegnelse || "",
        placename: house.supplerendebynavn?.navn || "",
        zipcode: house.postnummer.postnr,
        city: house.postnummer.navn,
      };
      fields.forEach((name) => {
        document.getElementById(`id_${name}`).value = values[name];
      });
      selectedId.value = adresse.id_lokalid;
      externalId.value = adresse.id_lokalid;
      document.getElementById("id_ext_address_accuracy").value = "";
      region.value = "";
      regionValue.value = "";
      document.getElementById("id_municipality").value = "";
      if (!overwrite.checked) {
        longitude.value = "";
        latitude.value = "";
      }
      error.hidden = true;
      try {
        const url = new URL(search.dataset.addressDataUrl, window.location.origin);
        url.searchParams.set("id", adresse.id_lokalid);
        const response = await fetch(url);
        const result = await response.json();
        if (!response.ok) throw new Error(result.error);
        if (selectedId.value !== adresse.id_lokalid) return;
        document.getElementById("id_ext_address_accuracy").value = result.accuracy;
        document.getElementById("id_municipality").value = result.name;
        region.value = result.region;
        regionValue.value = region.value;
        if (!overwrite.checked) {
          longitude.value = result.longitude == null ? "" : result.longitude.toFixed(6);
          latitude.value = result.latitude == null ? "" : result.latitude.toFixed(6);
        }
        if (!result.name || !result.region) {
          throw new Error("Kommunen eller regionen blev ikke fundet.");
        }
      } catch (err) {
        if (selectedId.value !== adresse.id_lokalid) return;
        error.textContent = (err.message || "Kommune og region kunne ikke hentes.") +
          " Vælg manuel indtastning for at udfylde dem.";
        error.hidden = false;
      }
    },
  });

  [...editableFields, "region"].forEach((name) => {
    document.getElementById(`id_${name}`).addEventListener("input", () => {
      lookupRevision += 1;
      selectedId.value = "";
      externalId.value = "";
      document.getElementById("id_ext_address_accuracy").value = "";
      regionValue.value = region.value;
      if (!overwrite.checked) {
        longitude.value = "";
        latitude.value = "";
      }
    });
  });
  search.addEventListener("input", () => {
    selectedId.value = "";
  });
  search.addEventListener("address:error", () => {
    alert("Adressevælgeren kunne ikke hente adresser. Prøv igen.");
  });
});
