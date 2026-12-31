"use client";
import { use } from "react";
import { VisualAtlas } from "@/components/visual-atlas";
import { Atlas } from "@/components/atlas";
import { Encyclopedia } from "@/components/encyclopedia";
import {
  Usage,
  Settings,
  Sync,
  History,
  Approvals,
  Timeline,
} from "@/components/world-panels";
export default function Page({
  params,
}: {
  params: Promise<{ section: string }>;
}) {
  const { section } = use(params);
  return (
    <Atlas>
      {(auth) =>
        section === "images" || section === "gallery" ? (
          <VisualAtlas auth={auth} gallery={section === "gallery"} />
        ) : section === "ideas" ? (
          <History />
        ) : section === "approvals" ? (
          <Approvals auth={auth} />
        ) : section === "timeline" ? (
          <Timeline />
        ) : section === "settings" ? (
          <Settings auth={auth} />
        ) : section === "sync" ? (
          <Sync auth={auth} />
        ) : section === "usage" ? (
          <Usage />
        ) : section === "graph" ? (
          <Encyclopedia graph />
        ) : section === "encyclopedia" || section === "search" ? (
          <Encyclopedia search={section === "search"} />
        ) : (
          <h1>Bölüm bulunamadı</h1>
        )
      }
    </Atlas>
  );
}
