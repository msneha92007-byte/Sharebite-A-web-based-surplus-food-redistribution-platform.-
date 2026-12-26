/* ShareBite basic frontend validation and browser GPS capture. */
function validateForm(form) {
  const requiredFields = form.querySelectorAll("input[required], textarea[required], select[required]");
  for (const field of requiredFields) {
    if (!field.value.trim()) {
      alert("Please fill in all required fields.");
      field.focus();
      return false;
    }
  }
  return true;
}

function loginValidation(form) {
  const email = form.querySelector("#email");
  const password = form.querySelector("#password");
  if (!email.value.trim()) {
    alert("Please enter your email.");
    email.focus();
    return false;
  }
  if (!password.value.trim()) {
    alert("Please enter your password.");
    password.focus();
    return false;
  }
  return true;
}

document.addEventListener("DOMContentLoaded", function () {
  const locationButton = document.getElementById("getLocationBtn");
  if (!locationButton) return;

  const latitudeInput = document.getElementById("latitude");
  const longitudeInput = document.getElementById("longitude");
  const latitudeDisplay = document.getElementById("latitudeDisplay");
  const longitudeDisplay = document.getElementById("longitudeDisplay");
  const message = document.getElementById("locationMessage");
  const clearButton = document.getElementById("clearLocationBtn");

  locationButton.addEventListener("click", function () {
    if (!navigator.geolocation) {
      message.textContent = "Your browser does not support location access.";
      return;
    }

    message.textContent = "Requesting location permission…";
    locationButton.disabled = true;

    navigator.geolocation.getCurrentPosition(
      function (position) {
        const latitude = position.coords.latitude;
        const longitude = position.coords.longitude;

        latitudeInput.value = latitude;
        longitudeInput.value = longitude;
        latitudeDisplay.textContent = latitude.toFixed(6);
        longitudeDisplay.textContent = longitude.toFixed(6);
        message.textContent = "Location captured. Submit the pickup form to save these coordinates.";
        locationButton.disabled = false;
      },
      function (error) {
        let errorMessage = "Unable to get your location. Please try again.";
        if (error.code === error.PERMISSION_DENIED) {
          errorMessage = "Location permission was denied. Allow location access in your browser settings and try again.";
        } else if (error.code === error.POSITION_UNAVAILABLE) {
          errorMessage = "Your current location is unavailable. Check your device location settings and try again.";
        } else if (error.code === error.TIMEOUT) {
          errorMessage = "The location request timed out. Please try again.";
        }
        message.textContent = errorMessage;
        locationButton.disabled = false;
      },
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 }
    );
  });

  if (clearButton) {
    clearButton.addEventListener("click", function () {
      latitudeInput.value = "";
      longitudeInput.value = "";
      latitudeDisplay.textContent = "Not captured";
      longitudeDisplay.textContent = "Not captured";
      message.textContent = "Captured location cleared.";
    });
  }
});
