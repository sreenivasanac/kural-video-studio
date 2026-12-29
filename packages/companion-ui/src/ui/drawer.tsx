import { Dialog as Base } from "@base-ui/react/dialog";
import { X } from "lucide-react";
import type { ReactNode } from "react";

/** A panel over the companion on a desktop, a sheet from the bottom on a phone.
 *  `modal={false}` leaves the page usable, so a person can tune the pace while the talk plays. */
export function Drawer({ open, onClose, title, description, children, foot, modal = true }: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: ReactNode;
  children: ReactNode;
  foot?: ReactNode;
  modal?: boolean;
}) {
  return (
    <Base.Root open={open} modal={modal} disablePointerDismissal={!modal} onOpenChange={(next) => !next && onClose()}>
      <Base.Portal>
        <Base.Backdrop className={modal ? "scrim" : "scrim scrim-phone"} />
        <Base.Popup className="drawer">
          <div className="drawer-head">
            <div>
              <Base.Title className="dialog-title">{title}</Base.Title>
              {description && <Base.Description className="quiet">{description}</Base.Description>}
            </div>
            <Base.Close className="icbtn" aria-label="Close"><X size={18} strokeWidth={1.75} aria-hidden /></Base.Close>
          </div>
          <div className="drawer-body">{children}</div>
          {foot && <div className="drawer-foot">{foot}</div>}
        </Base.Popup>
      </Base.Portal>
    </Base.Root>
  );
}
