/**
 * bbsengine6.js - Core BBS engine module
 * @description Singleton providing AJAX, CSRF, sanitization, and interval management
 */
var bbsengine = (function() {
  /** @type {Object|null} */
  let instance = null;
  
  /** @type {RegExp} - Whitelist of valid request types */
  const VALID_REQUESTS = /^(currentmember\.moniker|currentmember\.id|config\.topbarupdateinterval|config\.getengineurl|join|topbar\.credits|topbar\.loginlogout|topbar\.greetings|nav)$/;

  /** @type {number} - Minimum interval in milliseconds */
  const MIN_INTERVAL_MS = 100;
  const MAX_INTERVAL_MS = 60 * 60 * 1000;

  return function() {
    if (!instance) {
      instance = {
        intervals: [],
        pendingTopbarUpdates: new Set(),
        /**
         * @description Log message to console if available
         * @param {string} message 
         */
        logentry: function(message) {
          if (typeof console === "object") {
            console.log(message);
          }
        },

        /**
         * @description Make AJAX request to bed endpoint
         * @param {string} req - Request type (validated against whitelist)
         * @param {boolean} [justcrc=false] - Return only checksum
         * @returns {Promise<Object>}
         * @throws {Error} If request type is invalid or AJAX fails
         */
        bedreq: async function(req, justcrc = false) {
          if (typeof req !== "string" || !VALID_REQUESTS.test(req)) {
            const error = new Error("Invalid request type: " + req);
            console.error(error.message);
            throw error;
          }

          this.logentry("bedreq.100: req=" + req + " justcrc=" + JSON.stringify(justcrc));

          try {
            return new Promise((resolve, reject) => {
              let url = ENGINEURL + "bed?req=" + encodeURIComponent(req);
              if (justcrc === true) {
                url += "&justcrc";
              }
              const ajaxOptions = {
                type: "GET",
                dataType: "json",
                timeout: 10000,
                url: url,
                error: (xhr, textStatus, errorThrown) => {
                  console.error("bed request failed: " + String(textStatus));
                  reject(new Error("Bed request failed: " + textStatus));
                },
                success: (data) => {
                  if (data === null || typeof data !== "object" || Array.isArray(data)) {
                    reject(new Error("Bed returned an invalid response"));
                    return;
                  }
                  resolve(data);
                },
              };
              $.ajax(ajaxOptions);
            });
          } catch (error) {
            if (error instanceof SyntaxError) {
              console.error("SyntaxError: " + error.message);
            } else {
              console.error("bedreq error: " + error.message);
            }
            throw error;
          }
        },

        /**
         * @description Get current user's moniker
         * @returns {Promise<string>}
         */
        getcurrentmoniker: async function() {
          const req = "currentmember.moniker";
          try {
            const data = await this.bedreq(req);
            return typeof data[req] === "string" ? data[req] : "";
          } catch (error) {
            console.error("error fetching " + req + ":", error.message);
            throw error;
          }
        },

        /**
         * @description Get current user's ID
         * @returns {Promise<string>}
         */
        getcurrentid: async function() {
          const req = "currentmember.id";
          try {
            const data = await this.bedreq(req);
            return data[req] ?? null;
          } catch (error) {
            console.error("error fetching " + req + ":", error.message);
            throw error;
          }
        },

        /**
         * @description Get topbar update interval from server
         * @returns {Promise<number>}
         */
        gettopbarupdateinterval: async function() {
          const req = "config.topbarupdateinterval";
          try {
            const data = await this.bedreq(req);
            const interval = data[req];
            return Number.isFinite(interval) ? interval : null;
          } catch (error) {
            console.error("error fetching " + req + ":", error.message);
            throw error;
          }
        },

        /**
         * @description Get engine URL
         * @returns {Promise<string>}
         */
        getengineurl: async function() {
          const req = "config.getengineurl";
          try {
            const data = await this.bedreq(req);
            return typeof data[req] === "string" ? data[req] : "";
          } catch (error) {
            console.error("error fetching " + req + ":", error.message);
            throw error;
          }
        },

        /**
         * @description Add a recurring interval
         * @param {number} interval - Interval in milliseconds
         * @param {string} note - Description of interval
         * @param {Function} func - Callback function
         */
        addinterval: function(interval, note, func) {
          if (!Number.isFinite(interval)
              || interval < MIN_INTERVAL_MS
              || interval > MAX_INTERVAL_MS
              || typeof func !== "function") {
            this.logentry("addinterval.100: " + note + ": invalid interval " + interval);
            return false;
          }
          let id = setInterval(func, interval);
          this.intervals.push([id, interval, func, note]);
          this.logentry("addinterval.110: id=" + id + " interval=" + interval + " note=" + note);
          return id;
        },

        /**
         * @description Cancel all managed intervals
         */
        cancelintervals: function() {
          this.logentry("cancelintervals.100: canceling " + this.intervals.length + " intervals");
          this.intervals.forEach(function(item) {
            const id = item[0];
            clearInterval(id);
          });
          this.intervals = [];
        },

        /**
         * @description Restart all previously stored intervals
         */
        restartintervals: function() {
          this.logentry("restartintervals.100: restarting " + this.intervals.length + " intervals");
          this.intervals.forEach(function(item, index, arr) {
            const interval = item[1];
            const func = item[2];
            const note = item[3];
            const id = setInterval(func, interval);
            arr[index][0] = id;
          });
        },

        /**
         * @description Update a topbar item via AJAX
         * @param {string} req - Request type (validated against whitelist)
         * @param {string} [css=""] - jQuery selector suffix
         */
        updatetopbaritem: async function(req, css = "") {
          let pendingKey = null;
          try {
            if (typeof req !== "string" || !VALID_REQUESTS.test(req)
                || typeof css !== "string"
                || !/^[A-Za-z0-9_.# -]{1,160}$/.test(css)) {
              throw new Error("Invalid topbar update request");
            }
            if (this.pendingTopbarUpdates.has(req)) {
              return;
            }
            this.pendingTopbarUpdates.add(req);
            pendingKey = req;

            const selector = $("#topbar " + css);
            if (selector.length === 0) {
              this.logentry("updatetopbaritem.100: selector not found");
              return;
            }

            const original = selector.clone().wrap("<div>").parent().html();
            if (typeof original !== "string") {
              return;
            }

            const checksum = await this.bedreq(req, true);
            if (typeof checksum.checksum !== "string" || this.checksum(original) === checksum.checksum) {
              return;
            }

            const response = await this.bedreq(req);
            if (typeof response.fragment !== "string") {
              throw new Error("Bed response did not contain a fragment");
            }

            // Same-origin fragment comes from the fixed bbsengine6 Smarty
            // templates; dynamic template values are HTML-escaped there.
            selector.fadeOut({
              duration: 350,
              complete: () => {
                selector.replaceWith(response.fragment);
                selector.fadeIn(550);
              }
            });
          } catch (error) {
            console.error("topbar update failed: " + String(error && error.message || error));
          } finally {
            if (pendingKey !== null) {
              this.pendingTopbarUpdates.delete(pendingKey);
            }
          }
        },

        /**
         * @description Calculate CRC32 checksum of string
         * @param {string} str 
         * @returns {string} - 8-character hex string
         */
        checksum: function(str) {
          let crc = 0xffffffff;
          for (let i = 0; i < str.length; i++) {
            crc ^= str.charCodeAt(i);
            for (let j = 0; j < 8; j++) {
              crc = (crc >>> 1) ^ (-(crc & 1) & 0xedb88320);
            }
          }
          crc ^= 0xffffffff;
          return ("00000000" + (crc >>> 0).toString(16)).slice(-8).toUpperCase();
        },

        /**
         * @description Sanitize HTML using DOMPurify, fallback to escaped text
         * @param {string} dirty - Raw HTML string
         * @returns {string} - Sanitized HTML
         */
        sanitize: function(dirty) {
          if (typeof dirty !== "string") {
            return "";
          }
          if (typeof DOMPurify !== "undefined") {
            return DOMPurify.sanitize(dirty);
          }
          if (typeof console === "object") {
            console.error("DOMPurify not loaded - returning escaped text");
          }
          return dirty.replace(/[&<>"']/g, (character) => ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#x27;",
          })[character]);
        },

        /**
         * @description Get CSRF token from window object
         * @returns {string}
         */
        getCsrfToken: function() {
          return window.CSRF_TOKEN || "";
        },

      };
    }
    return instance;
  };
})();
