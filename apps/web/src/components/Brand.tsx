import { AudioLines } from "lucide-react";
import { Link } from "react-router-dom";
import { APP_NAME } from "../config";

export function Brand() {
  return (
    <Link to="/" className="brand">
      <AudioLines size={20} strokeWidth={2} aria-hidden /> {APP_NAME}
    </Link>
  );
}
