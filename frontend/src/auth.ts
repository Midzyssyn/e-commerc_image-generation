const KEY = "pig_operator";

export function loadStoredOperator(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export function storeOperator(operatorId: string) {
  localStorage.setItem(KEY, operatorId);
}

export function clearOperator() {
  localStorage.removeItem(KEY);
}
