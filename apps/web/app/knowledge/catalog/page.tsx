import { redirect } from "next/navigation";

export default function Page() {
  redirect("/knowledge/search?mode=classification");
}
