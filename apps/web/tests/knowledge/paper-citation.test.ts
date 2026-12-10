import assert from "node:assert/strict";
import test from "node:test";
import { formatBibTeX, formatCitationText, generateCitationFilename, generateCitationKey } from "../../features/knowledge/paper/paper-citation";

const paper = {
  id: "paper-1",
  title: "A {Careful} Study of AI",
  authors: ["Alice Smith", "Bob Jones"],
  year: 2024,
  venue: "Journal of Tests",
  doi: "10.1234/example",
};

test("论文通用引用只展示实际提供的书目信息", () => {
  assert.equal(formatCitationText({ ...paper, authors: [], year: null, venue: null, doi: null }), "A {Careful} Study of AI.");
  assert.equal(formatCitationText(paper), "Alice Smith, Bob Jones. (2024). A {Careful} Study of AI. Journal of Tests. https://doi.org/10.1234/example");
});

test("BibTeX 使用保守的 misc 类型并转义特殊字符", () => {
  assert.equal(formatBibTeX(paper), [
    "@misc{smith2024aCarefulStudyOfAI,",
    "  author = {Alice Smith and Bob Jones},",
    "  title = {A \\{Careful\\} Study of AI},",
    "  year = {2024},",
    "  howpublished = {Journal of Tests},",
    "  doi = {10.1234/example}",
    "}",
  ].join("\n"));
});

test("引用 key 对相同元数据稳定，标题变化时更新", () => {
  assert.equal(generateCitationKey(paper), "smith2024aCarefulStudyOfAI");
  assert.equal(generateCitationKey(paper), generateCitationKey({ ...paper }));
  assert.notEqual(generateCitationKey(paper), generateCitationKey({ ...paper, title: "Another Paper" }));
});

test("BibTeX 文件名来自安全化论文标题", () => {
  assert.equal(generateCitationFilename("A Study: AI/ML?"), "A Study_ AI_ML_");
  assert.equal(generateCitationFilename("...   "), "paper");
});
