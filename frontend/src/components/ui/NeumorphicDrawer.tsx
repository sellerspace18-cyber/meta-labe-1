"use client";

import { DetailDrawer, type DetailDrawerProps } from "./DetailDrawer";

export type NeumorphicDrawerProps = DetailDrawerProps;

export function NeumorphicDrawer(props: NeumorphicDrawerProps) {
  return <DetailDrawer {...props} />;
}
