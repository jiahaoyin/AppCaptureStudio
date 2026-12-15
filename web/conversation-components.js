import "@loquix/core/define/define-message-item";
import "@loquix/core/define/define-message-content";
import "@loquix/core/define/define-chat-composer";
import "@loquix/core/define/define-tool-call";
import DOMPurify from "dompurify";
import { marked } from "marked";

window.renderAgentMarkdown = (element, text) => {
  const fragment = DOMPurify.sanitize(marked.parse(text), {
    RETURN_DOM_FRAGMENT: true,
    FORBID_TAGS: ["img", "iframe", "form", "input", "style"],
    FORBID_ATTR: ["style", "id", "name"],
  });
  for (const link of fragment.querySelectorAll("a[href]")) {
    if (!/^https?:\/\//i.test(link.getAttribute("href"))) {
      link.replaceWith(document.createTextNode(link.textContent));
    } else {
      link.target = "_blank";
      link.rel = "noopener noreferrer";
    }
  }
  element.replaceChildren(fragment);
};
