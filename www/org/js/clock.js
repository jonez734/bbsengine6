/** Legacy org clock entry point, implemented with the bbsengine6 client API. */
$(document).ready(function () {
  "use strict";

  const be = typeof bbsengine === "function" ? bbsengine() : null;
  const $clock = $("#clock");
  if (!be || typeof be.addinterval !== "function" || $clock.length === 0) {
    return;
  }

  let colonVisible = true;

  function updateClock() {
    const now = new Date();
    let hours = now.getHours();
    const minutes = String(now.getMinutes()).padStart(2, "0");
    const meridian = hours < 12 ? "AM" : "PM";
    hours = hours % 12 || 12;

    const $colon = $clock.find(".flashingcolon");
    if ($colon.length > 0) {
      $colon.css("visibility", colonVisible ? "visible" : "hidden");
      colonVisible = !colonVisible;
    }

    $clock.find(".currenthours").text(hours);
    $clock.find(".currentminutes").text(minutes);
    $clock.find(".meridian").text(meridian);
  }

  updateClock();
  be.addinterval(1000, "org clock", updateClock);
});
