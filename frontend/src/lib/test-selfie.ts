export function browserSelfie(key: string, action: "load" | "save" | "remove", file?: File): Promise<File | null> {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open("jhalak-guest-preview", 1);
    open.onupgradeneeded = () => open.result.createObjectStore("selfies");
    open.onerror = () => reject(open.error);
    open.onsuccess = () => {
      const db = open.result;
      const transaction = db.transaction("selfies", action === "load" ? "readonly" : "readwrite");
      const store = transaction.objectStore("selfies");
      const request = action === "load" ? store.get(key)
        : action === "save" ? store.put(file, key) : store.delete(key);
      transaction.oncomplete = () => {
        db.close();
        resolve(request.result instanceof File ? request.result : null);
      };
      transaction.onabort = () => {
        db.close();
        reject(transaction.error);
      };
    };
  });
}
