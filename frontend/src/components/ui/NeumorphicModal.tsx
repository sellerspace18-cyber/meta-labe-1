"use client";

import { Modal, type ModalProps } from "./Modal";

export type NeumorphicModalProps = ModalProps;

export function NeumorphicModal(props: NeumorphicModalProps) {
  return <Modal {...props} />;
}
