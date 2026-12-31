export type Status = "canon" | "draft" | "proposed" | "deprecated";
export const statusLabel: Record<string, string> = {
  conflicts: "Çakışmalar var",
  ready: "Hazır",
  partial: "Kısmi",
  not_indexed: "Dizin oluşturulmadı",
  stale: "Sürüm değişti",
  running: "Çalışıyor",
  generating: "Görsel üretiliyor",
  publishing: "Görsel kasaya kaydediliyor",
  uncertain: "Üretim sonucu belirsiz",
  waiting_approval: "Onay bekliyor",
  canon: "Kanon",
  draft: "Taslak",
  proposed: "Öneri",
  deprecated: "Kullanım dışı",
  pending: "Bekliyor",
  queued: "Sırada",
  pending_queue: "Bağlantı bekliyor",
  processing: "İşleniyor",
  approved: "Onaylandı",
  awaiting_approval: "Onay bekliyor",
  blocked_provider: "Sağlayıcı bekleniyor",
  budget_exhausted: "Bütçe sınırı",
  completed: "Tamamlandı",
  failed: "Başarısız",
  dead_letter: "İnceleme gerekiyor",
  rejected: "Reddedildi",
  stale_approval: "Sürüm değişti",
  cancelled: "İptal edildi",
  expired: "Süresi doldu",
  submitted: "Gönderildi",
  retry: "Yeniden denenecek",
  blocked: "İnceleme gerekiyor",
};
export const typeLabel: Record<string, string> = {
  race: "Irk",
  races: "Irklar",
  country: "Ülke",
  kingdom: "Krallık",
  region: "Bölge",
  city: "Şehir",
  settlement: "Yerleşim",
  character: "Karakter",
  creature: "Yaratık",
  language: "Dil",
  religion: "İnanç",
  mythology: "Mitoloji",
  military: "Askerî yapı",
  culture: "Kültür",
  era: "Çağ",
  event: "Olay",
  war: "Savaş",
  artifact: "Eser",
  magic_system: "Büyü",
  chapter: "Bölüm",
  scene: "Sahne",
  custom: "Diğer",
};
export type Source = {
  entity_id?: string;
  revision?: string;
  checksum?: string;
  name?: string;
  status?: string;
  document?: string;
  passage?: string;
  reference?: string;
};
export type Entity = {
  id: string;
  name: string;
  type: string;
  status: Status;
  aliases: string[];
  revision: string;
  checksum: string;
  path: string;
  sources: Source[];
  markdown?: string;
  external_change?: boolean;
  available?: boolean;
};
export type Page<T> = { items: T[]; has_more: boolean };
export type Finding = {
  kind: string;
  explanation: string;
  source_entity_ids: string[];
  quote: string;
};
export type Proposal = {
  operation: string;
  entity_id: string;
  before: string;
  after: string;
  expected_revision: string | null;
  expected_checksum: string | null;
  status: string;
  risk: string;
  sources: Source[];
};
export type Task = {
  task_id: string;
  status: string;
  original: string;
  corrected_text?: string | null;
  sources: Source[];
  findings: Finding[];
  proposal?: Proposal | null;
  entity_id?: string | null;
  message?: string;
  error?: string | null;
  image_id?: string | null;
  image_brief?: {
    description: string;
    source_entity_ids: string[];
    unknown_details: string[];
  };
};
export type Approval = {
  id: string;
  task_id: string;
  proposal_hash: string;
  status: string;
  proposal: Proposal;
  creation?: { name: string; entity_type: string } | null;
};
export type Relation = {
  target_id: string | null;
  target: string;
  type: string;
  source_entity: string;
  source_document: string;
  source_revision: string;
  resolved: boolean;
  attachment: boolean;
};
export type Transcription = {
  id: string;
  status: string;
  transcript: string | null;
  duration_seconds: number;
  created_at: string;
  error: string | null;
  message: string;
  estimated_cost_micros: number;
  reserved_cost_micros: number;
};
export type Idea = {
  idempotency_key: string;
  text: string;
  intent?: string;
  target_entity_id?: string;
  source_entity_ids?: string[];
  name?: string;
  entity_type?: string;
};
export function date(value: string) {
  return new Intl.DateTimeFormat("tr-TR", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}
export function money(micros: number) {
  return new Intl.NumberFormat("tr-TR", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 6,
  }).format(micros / 1_000_000);
}
export function message(error: unknown) {
  return error instanceof Error
    ? error.message
    : "İşlem tamamlanamadı. Lütfen yeniden deneyin.";
}

export function markdownBody(document: string) {
  return document.replace(/^\uFEFF?---\r?\n[\s\S]*?\r?\n---(?:\r?\n|$)/, "");
}
