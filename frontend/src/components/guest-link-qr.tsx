"use client";

import { useEffect, useState } from "react";
import QRCode from "qrcode";
import { SiteIcon } from "@/components/site-icon";

export default function GuestLinkQr({ url, slug }: { url: string; slug: string }) {
  const [image, setImage] = useState("");
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    void QRCode.toDataURL(url, { width: 384, margin: 4, errorCorrectionLevel: "M" })
      .then(result => { if (active) setImage(result); })
      .catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [url]);

  if (failed) return <p className="error" role="status">Couldn’t create the QR code. You can still copy the event link.</p>;
  if (!image) return <p className="muted" role="status">Creating QR code…</p>;

  return (
    <div className="manage-qr">
      {/* A generated data URL needs no image optimization. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={image} width={128} height={128} alt="QR code that opens the guest event link" />
      <a href={image} download={slug + "-qr.png"} className="btn dashboard-button"><SiteIcon name="download" /> Download QR code</a>
    </div>
  );
}
