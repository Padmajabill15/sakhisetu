// Local record store. Storage is behind a small adapter so the logic can be tested
// without a browser. All records are device-local: syncStatus is always "local"
// because no synchronization service exists yet.

export const STORES = { beneficiaries: "beneficiaries", followups: "followups" };

export function newId() {
  if (globalThis.crypto && typeof globalThis.crypto.randomUUID === "function") {
    return globalThis.crypto.randomUUID();
  }
  return `id-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

export function createMemoryAdapter() {
  const data = { beneficiaries: new Map(), followups: new Map() };
  return {
    async getAll(store) { return [...data[store].values()].map((v) => structuredClone(v)); },
    async get(store, id) { const v = data[store].get(id); return v ? structuredClone(v) : undefined; },
    async put(store, value) { data[store].set(value.id, structuredClone(value)); },
    async remove(store, id) { data[store].delete(id); },
    async clear(store) { data[store].clear(); },
  };
}

// Schema migrations, one per version, applied in order from the stored version.
// To change the schema: append a function here (never edit an earlier one); DB_VERSION follows.
export const MIGRATIONS = [
  // v1: initial stores
  (db) => { for (const store of Object.values(STORES)) db.createObjectStore(store, { keyPath: "id" }); },
];
export const DB_VERSION = MIGRATIONS.length;

export function upgradeSchema(db, oldVersion, newVersion = DB_VERSION) {
  for (let v = oldVersion; v < newVersion; v++) MIGRATIONS[v](db);
}

// "quota" for a full disk/quota error, otherwise "storage"; the UI maps these to messages.
export function classifyStorageError(error) {
  const name = error && error.name;
  return name === "QuotaExceededError" || (error && error.code === 22) ? "quota" : "storage";
}

export function createIndexedDbAdapter(name = "sakhisetu", indexedDb = globalThis.indexedDB) {
  const opened = new Promise((resolve, reject) => {
    const request = indexedDb.open(name, DB_VERSION);
    request.onupgradeneeded = (event) => upgradeSchema(request.result, event.oldVersion);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
  const run = async (store, mode, action) => {
    const db = await opened;
    return new Promise((resolve, reject) => {
      const tx = db.transaction(store, mode);
      const request = action(tx.objectStore(store));
      tx.oncomplete = () => resolve(request ? request.result : undefined);
      tx.onerror = () => reject(tx.error);
      tx.onabort = () => reject(tx.error);
    });
  };
  return {
    getAll: (store) => run(store, "readonly", (s) => s.getAll()),
    get: (store, id) => run(store, "readonly", (s) => s.get(id)),
    put: (store, value) => run(store, "readwrite", (s) => s.put(value)),
    remove: (store, id) => run(store, "readwrite", (s) => s.delete(id)),
    clear: (store) => run(store, "readwrite", (s) => s.clear()),
  };
}

export function createStore(adapter, now = () => new Date().toISOString()) {
  const stamp = (fields) => ({ id: newId(), ...fields, createdAt: now(), syncStatus: "local" });
  return {
    async addBeneficiary(fields) {
      const record = stamp(fields);
      await adapter.put(STORES.beneficiaries, record);
      return record;
    },
    async addFollowUp(fields) {
      if (!(await adapter.get(STORES.beneficiaries, fields.beneficiaryId))) {
        throw new Error("Unknown beneficiary");
      }
      const record = stamp(fields);
      await adapter.put(STORES.followups, record);
      return record;
    },
    async listBeneficiaries() {
      const all = await adapter.getAll(STORES.beneficiaries);
      return all.sort((a, b) => b.createdAt.localeCompare(a.createdAt));
    },
    async getBeneficiary(id) { return adapter.get(STORES.beneficiaries, id); },
    async getFollowUp(id) { return adapter.get(STORES.followups, id); },
    async listFollowUps(beneficiaryId) {
      const all = await adapter.getAll(STORES.followups);
      return all
        .filter((f) => !beneficiaryId || f.beneficiaryId === beneficiaryId)
        .sort((a, b) => b.visitDate.localeCompare(a.visitDate) || b.createdAt.localeCompare(a.createdAt));
    },
    async deleteBeneficiary(id) {
      for (const f of await this.listFollowUps(id)) await adapter.remove(STORES.followups, f.id);
      await adapter.remove(STORES.beneficiaries, id);
    },
    // Everything on this device as plain JSON (for the worker to keep a copy).
    async exportAll() {
      return {
        app: "SakhiSetu",
        schemaVersion: DB_VERSION,
        exportedAt: now(),
        beneficiaries: await adapter.getAll(STORES.beneficiaries),
        followups: await adapter.getAll(STORES.followups),
      };
    },
    async clearAll() {
      await adapter.clear(STORES.followups);
      await adapter.clear(STORES.beneficiaries);
    },
  };
}
