import { redirect } from "next/navigation";

export default function HomePage() {
  redirect("/meta-hierarchy/tree");
}
