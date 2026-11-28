"use client";

/** Fetch an image and convert it to PNG (the format browsers accept on the clipboard). */
async function toPngBlob(url: string): Promise<Blob> {
  const blob = await (await fetch(url)).blob();
  const bitmap = await createImageBitmap(blob);
  const canvas = document.createElement("canvas");
  canvas.width = bitmap.width;
  canvas.height = bitmap.height;
  canvas.getContext("2d")?.drawImage(bitmap, 0, 0);
  return new Promise((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("PNG conversion failed"))), "image/png"));
}

/**
 * Put an image on the clipboard so it can be pasted (Ctrl+V) into WhatsApp,
 * Gmail, Outlook... Returns false where the browser does not allow it
 * (e.g. the dashboard opened over plain http from another device).
 */
export async function copyImageToClipboard(url: string): Promise<boolean> {
  try {
    if (!window.isSecureContext || !navigator.clipboard || typeof ClipboardItem === "undefined") return false;
    // Passing the promise keeps the click's user activation in Safari.
    await navigator.clipboard.write([new ClipboardItem({ "image/png": toPngBlob(url) })]);
    return true;
  } catch {
    return false;
  }
}

export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

/** Share text + image through the phone/OS share sheet where supported. */
export async function shareImageWithText(url: string, text: string, title: string): Promise<boolean> {
  try {
    const blob = await (await fetch(url)).blob();
    const file = new File([blob], "dhampur-green.jpg", { type: blob.type || "image/jpeg" });
    if (!navigator.canShare?.({ files: [file] })) return false;
    await navigator.share({ files: [file], text, title });
    return true;
  } catch {
    return false;
  }
}

export const canShareFiles = () => {
  if (typeof navigator === "undefined" || typeof navigator.canShare !== "function" || typeof File === "undefined") return false;
  try {
    return navigator.canShare({ files: [new File([new Blob(["x"], { type: "image/jpeg" })], "x.jpg", { type: "image/jpeg" })] });
  } catch {
    return false;
  }
};
