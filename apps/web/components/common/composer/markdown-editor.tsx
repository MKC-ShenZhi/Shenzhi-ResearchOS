"use client";

import { useEffect, useRef, type KeyboardEvent } from "react";
import { CrepeBuilder } from "@milkdown/crepe/builder";
import { codeMirror } from "@milkdown/crepe/feature/code-mirror";
import { latex } from "@milkdown/crepe/feature/latex";
import { editorViewCtx, editorViewOptionsCtx, parserCtx, serializerCtx } from "@milkdown/kit/core";
import { chainCommands, createParagraphNear, liftEmptyBlock, newlineInCode, splitBlock } from "@milkdown/kit/prose/commands";
import { Slice, type Node } from "@milkdown/kit/prose/model";
import { splitListItem } from "@milkdown/kit/prose/schema-list";
import { Plugin } from "@milkdown/kit/prose/state";
import { Decoration, DecorationSet } from "@milkdown/kit/prose/view";
import { $prose } from "@milkdown/kit/utils";
import "katex/dist/katex.min.css";
import "./markdown-editor.css";

interface MarkdownEditorProps {
  value: string;
  onChange: (markdown: string) => void;
  onKeyDown: (event: KeyboardEvent<HTMLElement>) => void;
  placeholder: string;
  disabled?: boolean;
  maxLength: number;
}

/** Only Markdown leaves this browser editor; the Composer/API contract stays a string. */
export function MarkdownEditor(props: MarkdownEditorProps) {
  const rootRef = useRef<HTMLDivElement>(null);
  const editorRef = useRef<CrepeBuilder | null>(null);
  const latestRef = useRef(props);
  const valueRef = useRef(props.value);
  const replacingRef = useRef(false);

  useEffect(() => {
    latestRef.current = props;
    const editor = editorRef.current;
    if (!editor) return;
    editor.setReadonly(Boolean(props.disabled));
    editor.editor.action((ctx) => {
      const view = ctx.get(editorViewCtx);
      view.setProps({ attributes: {
        role: "textbox", "aria-multiline": "true",
        "aria-label": props.placeholder, "aria-disabled": String(Boolean(props.disabled)),
      } });
      if (props.value !== valueRef.current) {
        const doc = ctx.get(parserCtx)(props.value);
        if (!doc) return;
        replacingRef.current = true;
        try {
          view.dispatch(view.state.tr
            .replace(0, view.state.doc.content.size, new Slice(doc.content, 0, 0))
            .setMeta("addToHistory", false));
          valueRef.current = props.value;
        } finally {
          replacingRef.current = false;
        }
      }
    });
  }, [props]);

  useEffect(() => {
    const root = rootRef.current;
    if (!root) return;
    // Each effect owns its mount, including overlapping Strict Mode create/destroy.
    const mount = document.createElement("div");
    root.appendChild(mount);
    let disposed = false;
    let ready = false;
    const initialValue = latestRef.current.value;
    const editor = new CrepeBuilder({ root: mount, defaultValue: initialValue })
      .addFeature(codeMirror, { previewOnlyByDefault: false })
      .addFeature(latex, { katexOptions: { throwOnError: false, trust: false } });

    editor.editor.config((ctx) => {
      ctx.update(editorViewOptionsCtx, (previous) => ({
        ...previous,
        editable: () => !latestRef.current.disabled,
        attributes: { role: "textbox", "aria-multiline": "true", "aria-label": latestRef.current.placeholder },
        handleKeyDown: (view, event) => {
          if (event.key !== "Enter" || !event.shiftKey || event.isComposing || view.composing) return false;
          // Shift+Enter starts a new paragraph/list item, as Enter normally would
          // in a document editor. Plain Enter remains the Composer's send action.
          const listItem = view.state.schema.nodes.list_item;
          return chainCommands(
            newlineInCode,
            ...(listItem ? [splitListItem(listItem)] : []),
            createParagraphNear, liftEmptyBlock, splitBlock,
          )(view.state, view.dispatch, view);
        },
      }));
    }).use($prose((ctx) => {
      const serialize = (doc: Node) =>
        ctx.get(serializerCtx)(doc).replace(/\n$/, "");
      return new Plugin({
        filterTransaction: (transaction, state) => {
          if (!transaction.docChanged || replacingRef.current) return true;
          const length = serialize(transaction.doc).length;
          return length <= latestRef.current.maxLength || length <= serialize(state.doc).length;
        },
        props: {
          decorations: (state) => {
            const first = state.doc.firstChild;
            if (state.doc.childCount !== 1 || !first || first.content.size) return null;
            return DecorationSet.create(state.doc, [Decoration.node(0, first.nodeSize, { class: "composer-editor-empty" })]);
          },
        },
        view: () => ({
          update: (view, previous) => {
            if (!ready || disposed || replacingRef.current || view.state.doc.eq(previous.doc)) return;
            const markdown = serialize(view.state.doc);
            if (markdown === valueRef.current) return;
            valueRef.current = markdown;
            // Synchronous transaction updates avoid a debounced listener sending
            // stale content when the user immediately presses Enter or Send.
            latestRef.current.onChange(markdown);
          },
        }),
      });
    }));

    const created = editor.create().then(() => {
      if (disposed) return;
      ready = true;
      editorRef.current = editor;
      editor.setReadonly(Boolean(latestRef.current.disabled));
      // A prompt can be filled or cleared while the editor is still loading.
      editor.editor.action((ctx) => {
        const view = ctx.get(editorViewCtx);
        const value = latestRef.current.value;
        if (value !== initialValue) {
          const doc = ctx.get(parserCtx)(value);
          if (doc) {
            replacingRef.current = true;
            try {
              view.dispatch(view.state.tr.replace(0, view.state.doc.content.size, new Slice(doc.content, 0, 0)).setMeta("addToHistory", false));
            } finally {
              replacingRef.current = false;
            }
          }
        }
        valueRef.current = value;
      });
    });

    return () => {
      disposed = true;
      if (editorRef.current === editor) editorRef.current = null;
      mount.remove();
      void created.then(() => editor.destroy());
    };
  }, []);

  return (
    <div
      ref={rootRef}
      data-placeholder={props.placeholder}
      className="composer-markdown-editor h-[3.25rem] min-h-[3.25rem] w-full overflow-y-auto bg-transparent px-0.5 text-base leading-relaxed text-ink sm:text-[15px]"
      onKeyDownCapture={(event) => {
        if ((event.target as HTMLElement).closest(".milkdown-latex-inline-edit")) return;
        props.onKeyDown(event);
        if (event.defaultPrevented) event.stopPropagation();
      }}
      onClick={(event) => {
        // A block formula is rendered by default; clicking it focuses its
        // existing Crepe input, without adding a formatting toolbar.
        if (props.disabled) return;
        const preview = (event.target as HTMLElement).closest(".preview-panel");
        preview?.closest(".milkdown-code-block")?.querySelector<HTMLElement>(".cm-content")?.focus();
      }}
    />
  );
}
