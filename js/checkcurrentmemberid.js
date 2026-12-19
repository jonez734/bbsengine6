/**
 * checkcurrentmemberid.js - Check and log current member info
 * @description Fetches current user moniker for debugging/audit
 */
$(document).ready(function() {
  'use strict';

  async function checkcurrentmemberid() {
    const be = typeof bbsengine === "function" ? bbsengine() : null;
    if (!be) {
      console.error("checkcurrentmemberid.100: bbsengine() returned null");
      return;
    }

    try {
      const currentmoniker = await be.getcurrentmoniker();
      be.logentry("checkcurrentmemberid.110: current member state checked");
    } catch (err) {
      console.error("checkcurrentmemberid.120: error fetching moniker:", err);
    }
  }

  checkcurrentmemberid();
});
