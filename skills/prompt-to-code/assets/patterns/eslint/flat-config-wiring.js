// TEMPLATE: wiring a local custom rule into an existing flat config.
// Merge this shape into the project's eslint.config.js — do not replace the
// file; add the import and append the config object. Scope (`files`) is
// mandatory: derive the narrowest globs the evidence supports.

const preferLodashEs = require("./eslint-rules/prefer-lodash-es.js");

module.exports = [
  // ...the project's existing config entries stay untouched...
  {
    files: ["src/**/*.{js,jsx,ts,tsx}"], // scope: never blanket
    plugins: {
      project: {
        rules: { "prefer-lodash-es": preferLodashEs },
      },
    },
    rules: {
      // severity decided at compile time: "error" (block) or "warn"
      "project/prefer-lodash-es": "error",
    },
  },
];
