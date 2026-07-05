"use strict";

// TEMPLATE: RuleTester pair for the custom rule (>=1 valid, >=1 invalid).
// This test is also the drift detector: if an ESLint upgrade changes rule
// semantics, this fails at the next local test run.
// Runs standalone (`node prefer-lodash-es.test.js`) or under the project's
// test runner — place it wherever the project keeps its tests.

const { RuleTester } = require("eslint");
const rule = require("./prefer-lodash-es.js");

const ruleTester = new RuleTester({
  languageOptions: { ecmaVersion: "latest", sourceType: "module" },
});

ruleTester.run("prefer-lodash-es", rule, {
  valid: [
    { code: "import merge from 'lodash-es';" },
    { code: "import fs from 'node:fs';" },
  ],
  invalid: [
    {
      code: "import merge from 'lodash';",
      errors: [{ messageId: "violation" }],
    },
  ],
});

console.log("prefer-lodash-es: rule tests passed");
