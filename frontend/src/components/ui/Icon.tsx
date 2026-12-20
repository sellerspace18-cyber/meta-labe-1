import type { HTMLAttributes } from "react";

export interface IconProps extends HTMLAttributes<HTMLElement> {
  name: string;
  type?: "solid" | "regular" | "brands";
}

export function Icon({ name, type = "solid", className = "", ...props }: IconProps) {
  return (
    <i
      aria-hidden="true"
      className={`fa-${type} fa-${name} ${className}`.trim()}
      {...props}
    />
  );
}
