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
      window.open(`https://wa.me/${number}?text=${encodeURIComponent(text)}`, "_blank", "noopener");
      toast("Copying images is blocked in this browser: the chat opened with the message, attach the banner manually", "error");
      onOpened();
      return;
    }
    window.open(`https://wa.me/${number}`, "_blank", "noopener");
    setStep(1);
    toast("Banner copied. In the chat press Ctrl+V: the banner appears with a caption box. Then click step 2 here.");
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
      <p className="flex items-start gap-1.5 text-[11px] text-muted">
        <MessageCircle size={12} className="mt-0.5 shrink-0" />
        In WhatsApp: <b>Ctrl+V</b> (banner + caption box) → step 2 → click the caption box, <b>Ctrl+V</b> → <b>Enter</b>. The customer
        gets one message: the banner with your text under it.
      </p>
    </div>
  );
}
