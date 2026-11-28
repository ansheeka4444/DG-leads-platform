"use client";

import { Check, ClipboardCopy, ImageIcon, MessageCircle, Share2 } from "lucide-react";
import { useEffect, useState } from "react";
import { canShareFiles, copyImageToClipboard, copyText, shareImageWithText } from "@/lib/clipboard";
import { useToast } from "./toast";
import { cn } from "./ui";

/**
 * Banner + message as ONE WhatsApp message.
 *
 * wa.me can only pre-type text, and a banner pasted next to typed text goes
 * out as a separate message. So: open the chat empty with the banner on the
 * clipboard -> Ctrl+V shows the banner with a CAPTION box -> copy the message
 * -> Ctrl+V into the caption -> Enter. Where the browser can hand files to the
 * WhatsApp app (phones, Chrome / Edge on Windows), one Share click does both.
 */
/**
 * Open the chat straight in the WhatsApp desktop / phone app (whatsapp://),
 * skipping the wa.me web page. If no app takes over (not installed), fall
 * back to WhatsApp Web's chat directly.
 */
export function openWhatsAppChat(number: string, text?: string) {
  const query = `phone=${number}${text ? `&text=${encodeURIComponent(text)}` : ""}`;
  let left = false;
  const onLeave = () => {
    left = true;
  };
  window.addEventListener("blur", onLeave, { once: true });
  document.addEventListener("visibilitychange", onLeave, { once: true });
  const link = document.createElement("a");
  link.href = `whatsapp://send?${query}`;
  link.click();
  window.setTimeout(() => {
    window.removeEventListener("blur", onLeave);
    document.removeEventListener("visibilitychange", onLeave);
    if (!left && document.hasFocus()) window.open(`https://web.whatsapp.com/send?${query}`, "_blank", "noopener");
  }, 2500);
}

export function WhatsAppBannerSend({
  number,
  banner,
  text,
  onOpened,
  compact,
}: {
  number: string;
  banner: string;
  text: string;
  onOpened: () => void;
  compact?: boolean;
}) {
  const toast = useToast();
  const [step, setStep] = useState<0 | 1 | 2>(0);
  const [share, setShare] = useState(false);

  useEffect(() => setShare(canShareFiles()), []);
  useEffect(() => setStep(0), [number]);

  const openWithBanner = async () => {
    if (!number) return toast("This lead has no WhatsApp-capable mobile number", "error");
    const copied = banner ? await copyImageToClipboard(banner) : false;
    if (!copied) {
      // Clipboard blocked: fall back to the typed message, banner attached by hand.
      openWhatsAppChat(number, text);
      toast("Copying images is blocked in this browser: the chat opened with the message, attach the banner manually", "error");
      onOpened();
      return;
    }
    // Empty chat on purpose: typed text + a pasted banner go out as TWO messages.
    openWhatsAppChat(number);
    setStep(1);
    toast("Banner copied. In WhatsApp press Ctrl+V (do not type anything first): the banner opens with a caption box. Then click step 2 here.");
    onOpened();
  };

  const copyCaption = async () => {
    if (await copyText(text)) {
      setStep(2);
      toast("Message copied. Click the caption box under the banner, press Ctrl+V, then Enter: one message with banner + text.");
    } else {
      toast("Could not copy the message", "error");
    }
  };

  const shareBoth = async () => {
    const ok = await shareImageWithText(banner, text, "Dhampur Green");
    if (ok) onOpened();
    else toast("Sharing is not available here: use steps 1 and 2", "error");
  };

  return (
    <div className="space-y-2">
      {share && (
        <button type="button" className="btn-primary w-full justify-center" onClick={() => void shareBoth()} disabled={!banner}>
          <Share2 size={15} /> Share banner + message together (choose WhatsApp)
        </button>
      )}
      <div className={cn("grid gap-2", !compact && "sm:grid-cols-2")}>
        <button
          type="button"
          className={cn(step === 0 && !share ? "btn-primary" : "btn-ghost", "justify-center")}
          onClick={() => void openWithBanner()}
          disabled={!banner || !number}
        >
          {step > 0 ? <Check size={15} /> : <ImageIcon size={15} />} 1. Copy banner &amp; open chat
        </button>
        <button
          type="button"
          className={cn(step === 1 ? "btn-primary" : "btn-ghost", "justify-center")}
          onClick={() => void copyCaption()}
          disabled={step === 0}
        >
          {step === 2 ? <Check size={15} /> : <ClipboardCopy size={15} />} 2. Copy message for the caption
        </button>
      </div>
      <ol className="space-y-0.5 rounded-xl bg-surface-2 px-3 py-2 text-[11px] text-muted">
        <li className="flex items-start gap-1.5">
          <MessageCircle size={12} className="mt-0.5 shrink-0 text-brand" />
          <span>
            <b className="text-fg">One message, like email:</b> the WhatsApp app opens on this chat. Press <b>Ctrl+V</b> first (don&apos;t
            type anything): the banner appears with a <b>caption box</b>.
          </span>
        </li>
        <li className="pl-[18px]">
          Click step 2, then click the caption box under the banner, <b>Ctrl+V</b>, <b>Enter</b>. Banner and text arrive together.
        </li>
      </ol>
    </div>
  );
}
