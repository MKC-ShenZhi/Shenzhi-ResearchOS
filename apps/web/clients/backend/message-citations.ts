/** Citation positions shared by wire validation and message-wide numbering. */
export function markdownCitationIds(content: string): string[] {
  return markdownCitations(content).map((citation) => citation.id);
}

export function markdownCitations(content: string): Array<{ id: string; offset: number }> {
  const citations: Array<{ id: string; offset: number }> = [];
  // Existing links already own their label; a citation example in it is literal.
  const text = content.replace(/!?\[(?:[^\[\]]|\[\[cite:[^\]]*\]\])*\]\([^)]*\)/g,
    // Keep source offsets without manufacturing indentation before later citations.
    (link) => link.replace(/[^\r\n]/g, "x"));
  let line = "", fence = "", inline = 0, math = "";
  let openingFence = false, inList = false;
  const write = (value: string) => {
    for (const character of value) {
      if (character !== "\n") { line += character; continue; }
      if (/^ {0,3}(?:[-+*]|\d+[.)])\s/.test(line)) inList = true;
      else if (/^\S/.test(line)) inList = false;
      if (fence) {
        if (openingFence) openingFence = false;
        else {
          const closing = /^ {0,3}(`{3,}|~{3,})[ \t\r]*$/.exec(line);
          if (closing && closing[1][0] === fence[0] && closing[1].length >= fence.length) fence = "";
        }
      }
      if (math === "$") math = "";
      line = "";
    }
  };
  let index = 0;
  while (index < text.length) {
    const character = text[index];
    if (fence || (!inList && /^(?: {4}|\t)/.test(line))) { write(character); index++; continue; }
    if (math) {
      if (text.startsWith(math, index)) { const closing = math; math = ""; write(closing); index += closing.length; }
      else { write(character); index++; }
      continue;
    }
    const lineStart = /^ {0,3}$/.test(line);
    if (character === "`" || (character === "~" && lineStart && !inline)) {
      let end = index + 1;
      while (text[end] === character) end++;
      const length = end - index;
      if (inline) { if (character === "`" && length === inline) inline = 0; }
      else if (lineStart && length >= 3) { fence = character.repeat(length); openingFence = true; }
      else if (character === "`") inline = length;
      write(text.slice(index, end)); index = end; continue;
    }
    if (inline) { write(character); index++; continue; }
    if (character === "\\") {
      const pair = text.slice(index, index + 2);
      if (pair === "\\(" || (pair === "\\[" && text[index + 2] !== "[")) math = pair === "\\(" ? "\\)" : "\\]";
      write(pair); index += pair.length; continue;
    }
    if (character === "$") { math = text.startsWith("$$", index) ? "$$" : "$"; write(math); index += math.length; continue; }
    if (text.startsWith("[[cite:", index)) {
      const end = text.indexOf("]]", index + 7);
      if (end >= 0) {
        const key = text.slice(index + 7, end);
        if (!/[\[\]\r\n]/.test(key)) { citations.push({ id: key, offset: index }); write(text.slice(index, end + 2)); index = end + 2; continue; }
      }
    }
    write(character); index++;
  }
  return citations;
}
