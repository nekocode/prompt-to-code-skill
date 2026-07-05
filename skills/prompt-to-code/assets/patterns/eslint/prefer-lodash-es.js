"use strict";

// TEMPLATE: ESLint custom rule (flat config, local plugin — no npm package).
// Worked example: forbid importing 'lodash' in favor of 'lodash-es'.
// Adapt: meta.docs.description, messages.violation, the AST visitor, and the
// provenance comment below. Keep the message naming the project rule in human
// language — "Violation: <project rule>" — never "this looks wrong".
//
// Provenance: <which correction / how many sessions this rule came from>.

module.exports = {
  meta: {
    type: "problem",
    docs: {
      description: "Violation: this project imports 'lodash-es', not 'lodash'.",
    },
    schema: [],
    messages: {
      violation:
        "Violation: this project imports 'lodash-es', not 'lodash' (tree-shaking). " +
        "Replace the import source with 'lodash-es'.",
    },
  },
  create(context) {
    return {
      ImportDeclaration(node) {
        if (node.source.value === "lodash") {
          context.report({ node, messageId: "violation" });
        }
      },
    };
  },
};
