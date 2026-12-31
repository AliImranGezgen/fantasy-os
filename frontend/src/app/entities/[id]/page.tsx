"use client";
import { use, useEffect, useState } from "react";
import { markdownBody } from "@/lib/world";
import Markdown from "react-markdown";
import Link from "next/link";
import { Atlas } from "@/components/atlas";
import { Pager } from "@/components/world-panels";
import { api } from "@/lib/api";
import {
  date,
  message,
  statusLabel,
  typeLabel,
  type Entity,
  type Page,
  type Relation,
} from "@/lib/world";
type Revision = { id: string; path: string; created_at: string };
function useData<T>(path: string): { data?: T; error?: string } {
  const [result, set] = useState<{ path: string; data?: T; error?: string }>();
  useEffect(() => {
    let live = true;
    api<T>(path)
      .then((data) => {
        if (live) set({ path, data });
      })
      .catch((e) => {
        if (live) set({ path, error: message(e) });
      });
    return () => {
      live = false;
    };
  }, [path]);
  return result?.path === path ? result : {};
}
function Links({ item, back = false }: { item: Entity; back?: boolean }) {
  const [offset, change] = useState(0);
  const { data, error } = useData<Page<Relation>>(
    `/v1/entities/${item.id}/relations?status=${item.status}&backlinks=${back}&limit=20&offset=${offset}`,
  );
  return (
    <>
      <h2>{back ? "Geri bağlantılar" : "İlişkiler"}</h2>
      {error && <p role="alert">{error}</p>}
      {data && (
        <>
          <ul>
            {data.items.map((r, i) => {
              const target = back ? r.source_entity : r.target_id,
                name = back ? r.source_document : r.target;
              return (
                <li key={i}>
                  {target ? (
                    <Link href={`/entities/${target}`}>{name}</Link>
                  ) : (
                    name
                  )}{" "}
                  · {r.type === "wikilink" ? "Bağlantı" : r.type}
                </li>
              );
            })}
          </ul>
          {!data.items.length && <p>Bu sayfada görünür bağlantı yok.</p>}
          <Pager offset={offset} more={data.has_more} change={change} />
        </>
      )}
    </>
  );
}
function Detail({ id }: { id: string }) {
  const [offset, change] = useState(0);
  const [large] = useState(() => {
    try {
      return localStorage.getItem("large-manuscript") === "true";
    } catch {
      return false;
    }
  });
  const { data: item, error } = useData<Entity>("/v1/entities/" + id);
  const history = useData<Page<Revision>>(
    `/v1/entities/${id}/revisions?limit=20&offset=${offset}`,
  );
  if (!item)
    return error ? (
      <p role="alert">{error}</p>
    ) : (
      <p role="status">Kayıt yükleniyor…</p>
    );
  const body = markdownBody(item.markdown ?? "");
  return (
    <>
      <h1>{item.name}</h1>
      <p>
        <span className="badge" data-status={item.status}>
          {statusLabel[item.status]}
        </span>
        {typeLabel[item.type] ?? item.type}
      </p>
      {item.external_change && (
        <p role="alert">
          Dosya dışarıdan değiştirildi. Dizin ve bağlantılar eski olabilir.
        </p>
      )}
      {!!item.aliases.length && <p>Diğer adlar · {item.aliases.join(", ")}</p>}
      <article className="manuscript" data-large={large}>
        <Markdown
          skipHtml
          allowedElements={[
            "p",
            "strong",
            "em",
            "blockquote",
            "code",
            "pre",
            "ul",
            "ol",
            "li",
            "h1",
            "h2",
            "h3",
            "h4",
            "hr",
            "br",
            "a",
          ]}
          components={{
            h1: "h2",
            a: ({ href, children }) =>
              href?.startsWith("#wiki-") ? (
                <Link href={`/search?status=${item.status}&q=${href.slice(6)}`}>
                  {children}
                </Link>
              ) : href && /^https?:\/\//i.test(href) ? (
                <a rel="noopener noreferrer" target="_blank" href={href}>
                  {children}
                </a>
              ) : (
                <>{children}</>
              ),
          }}
        >
          {body.replace(
            /!?\[\[([^\]\n|#]{1,200})(?:#[^\]\n|]*)?(?:\|([^\]\n]+))?\]\]/g,
            (_, target: string, label: string) =>
              `[${(label || target).replaceAll("[", "\\[")}](#wiki-${encodeURIComponent(target).replaceAll("(", "%28").replaceAll(")", "%29")})`,
          )}
        </Markdown>
      </article>
      <details>
        <summary>Özgün Markdown</summary>
        <pre>{item.markdown}</pre>
      </details>
      <h2>Kaynaklar</h2>
      {item.sources.map((s, i) => (
        <p key={i}>
          {s.reference ?? s.document} {s.revision}
        </p>
      ))}
      <Links item={item} />
      <Links item={item} back />
      <h2>Sürüm geçmişi</h2>
      {history.error && <p role="alert">{history.error}</p>}
      {history.data && (
        <>
          <ol className="atlas-list">
            {history.data.items.map((r) => (
              <li key={r.id}>
                {date(r.created_at)} · {r.path}
                <p>{r.id}</p>
              </li>
            ))}
          </ol>
          <Pager offset={offset} more={history.data.has_more} change={change} />
        </>
      )}
    </>
  );
}
export default function EntityPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = use(params);
  return <Atlas>{() => <Detail key={id} id={encodeURIComponent(id)} />}</Atlas>;
}
