import 'monaco-editor/esm/nls.messages.ja.js';
import * as monaco from 'monaco-editor/esm/vs/editor/edcore.main.js';

globalThis.MonacoEnvironment = {
    getWorker: () => new Worker(new URL('./editor.worker.js', import.meta.url), { type: 'module' })
};

const bridge = window.chrome.webview;
const model = monaco.editor.createModel('', 'plaintext');
const editor = monaco.editor.create(document.getElementById('editor'), {
    model,
    ariaLabel: '本文',
    automaticLayout: true,
    fontFamily: "'Cascadia Mono', 'BIZ UDGothic', monospace",
    padding: { top: 8, bottom: 8 },
    scrollBeyondLastLine: false,
    wordWrap: 'on',
    // 文章の入力では、コード向けの補助を使わない。
    minimap: { enabled: false },
    folding: false,
    links: false,
    quickSuggestions: false,
    wordBasedSuggestions: 'off',
    occurrencesHighlight: 'off',
    autoClosingBrackets: 'never',
    autoClosingQuotes: 'never',
    autoSurround: 'never',
    matchBrackets: 'never',
    unicodeHighlight: { ambiguousCharacters: false, invisibleCharacters: false, nonBasicASCII: false },
    unusualLineTerminators: 'off'
});

let documentId = 0;
let applyingDocument = false;
let statePending = false;

// revision は増え続ける番号。version は、元に戻して同じ内容になると前の値に戻る番号。
const readState = () => ({
    documentId,
    revision: model.getVersionId(),
    version: model.getAlternativeVersionId(),
    hasSelection: !editor.getSelection().isEmpty(),
    canUndo: model.canUndo(),
    canRedo: model.canRedo()
});

// 本文は送らず、状態だけを知らせる。続けて起きた変更は 1 回にまとめる。
function postState() {
    if (statePending || applyingDocument) return;
    statePending = true;
    queueMicrotask(() => {
        statePending = false;
        bridge.postMessage({ type: 'state', ...readState() });
    });
}

function setDocument(data) {
    applyingDocument = true;
    try {
        model.setValue(data.text);
        if (!/[\r\n]/.test(data.text)) model.setEOL(monaco.editor.EndOfLineSequence.CRLF);
        editor.setPosition({ lineNumber: 1, column: 1 });
        editor.setScrollTop(0);
        documentId = data.documentId;
    } finally {
        applyingDocument = false;
    }
    bridge.postMessage({ type: 'opened', ...readState() });
    editor.focus();
}

function replaceSelection(text) {
    editor.pushUndoStop();
    editor.executeEdits('ribbon', [{ range: editor.getSelection(), text, forceMoveMarkers: true }]);
    editor.pushUndoStop();
    editor.focus();
}

function runCommand(name) {
    if (name === 'selectAll') editor.setSelection(model.getFullModelRange());
    else editor.trigger('ribbon', name, null);
    editor.focus();
}

bridge.addEventListener('message', ({ data }) => {
    switch (data?.type) {
        case 'setDocument': setDocument(data); break;
        case 'setOptions':
            editor.updateOptions({ fontSize: data.fontSize, wordWrap: data.wordWrap ? 'on' : 'off' });
            monaco.editor.setTheme(data.dark ? 'vs-dark' : 'vs');
            break;
        case 'command': runCommand(data.name); break;
        case 'replaceSelection': replaceSelection(data.text); break;
    }
});

model.onDidChangeContent(postState);
editor.onDidChangeCursorSelection(postState);

// WebView2 にフォーカスがある間のキーは WinUI に届かないため、アプリのショートカットを転送する。
const shortcuts = {
    'Ctrl+KeyN': 'new', 'Ctrl+KeyO': 'open', 'Ctrl+KeyS': 'save',
    'Ctrl+Shift+KeyS': 'saveAs', 'Ctrl+F1': 'toggleRibbon'
};
window.addEventListener('keydown', event => {
    if (event.altKey || event.metaKey) return;
    const name = shortcuts[`${event.ctrlKey ? 'Ctrl+' : ''}${event.shiftKey ? 'Shift+' : ''}${event.code}`];
    if (!name) return;
    event.preventDefault();
    event.stopPropagation();
    if (!event.repeat) bridge.postMessage({ type: 'shortcut', name });
}, { capture: true });

// C# から ExecuteScriptAsync で呼ぶ。本文と番号を同じ時点で取り出す。
globalThis.host = {
    getDocument: () => ({ ...readState(), text: model.getValue() }),
    getSelectedText: () => model.getValueInRange(editor.getSelection())
};

bridge.postMessage({ type: 'ready' });
