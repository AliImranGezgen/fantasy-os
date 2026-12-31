"use client";
import { Atlas } from "@/components/atlas";
import { Capture } from "@/components/capture";
export default function Dashboard() {
  return <Atlas>{(auth) => <Capture auth={auth} />}</Atlas>;
}
