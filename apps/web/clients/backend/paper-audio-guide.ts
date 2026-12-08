import { apiBlob, expectedUserHeaders } from "./http";

export function synthesizePaperAudioGuide(userId: string, paperId: string, text: string, signal?: AbortSignal) {
  return apiBlob(`/papers/${encodeURIComponent(paperId)}/audio-guide/speech`, {
    method: "POST", headers: expectedUserHeaders(userId), body: JSON.stringify({ text, format: "mp3" }), signal, cache: "no-store",
  });
}
