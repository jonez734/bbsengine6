/**
 * topbar.js - Top navigation bar management
 * @description Handles fixed positioning, checksums, and polling
 */
$(document).ready(function() {
  'use strict';

  if (typeof ENGINEURL === "undefined") {
    console.error("topbar.100: ENGINEURL is not defined");
    return;
  }

  const topbar = $("#topbar");
  const be = typeof bbsengine === "function" ? bbsengine() : null;

  if (!be) {
    console.error("topbar.110: bbsengine() returned null");
    return;
  }

  if (topbar.length === 0) {
    return;
  }

  if (typeof topbar.offset === "function") {
    const offset = topbar.offset();
    if (offset && typeof offset === "object") {
      const navPos = offset.top;

      $(window).scroll(function() {
        const fixIT = $(this).scrollTop() >= navPos;

        if (fixIT === true) {
          topbar.addClass("fixed");
          be.logentry("topbar.120: added class 'fixed'");
        } else {
          topbar.removeClass("fixed");
          be.logentry("topbar.130: removed class 'fixed'");
        }
      });
    }
  }

  topbar.children().each(function() {
    const checksum = be.checksum($(this).html());
    $(this).data("checksum", checksum);
  });

  function polltopbar() {
    let oldtopbarfragment = topbar.html();
    let topbarfragment = topbar.html();

    $.ajax({
      method: "GET",
      dataType: "json",
      timeout: 10000,
      url: ENGINEURL + "get-topbar-content",
      error: function(jqxhr, textStatus, error) {
        be.logentry("topbar.140: error calling get-topbar-content");
      },
      success: function(payload) {
        if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
          be.logentry("topbar.150: empty payload");
          return;
        }
        const status = typeof payload.status === "string" ? payload.status : "";
        const data = payload.data;
        let topbarstatus = $("div#topbar .status");
        if (topbarstatus.length === 0) {
          topbarstatus = $('<div class="end status"></div>').appendTo(topbar);
          be.logentry("topbar.160: created status container");
        }
        topbarstatus.empty().append($('<div class="inner"></div>').text("[" + status + "]"));
        if (typeof data !== "string") {
          be.logentry("topbar.180: response data is not a fragment string");
          return;
        }
        topbarfragment = $.trim(data);
        oldtopbarfragment = $.trim(oldtopbarfragment);

        if (topbarfragment !== oldtopbarfragment) {
          be.logentry("topbar.170: updating topbar content");
          topbar.fadeOut({
            duration: 250,
            complete: function() {
              // The fragment is a same-origin, server-rendered Smarty template.
              topbar.html(topbarfragment);
              oldtopbarfragment = topbar.html();
              topbar.fadeIn(250);
            }
          });
        }
      }
    });
  }
});
