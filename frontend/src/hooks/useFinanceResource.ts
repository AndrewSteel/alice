import { useCallback, useEffect, useRef, useState } from "react";
import { FinanceError } from "@/services/financeApi";

interface State<T> {
  key: string | null;
  data: T | null;
  error: FinanceError | null;
  fetching: boolean;
}

/**
 * PROJ-175: one API call per key. Reloads only when the key or `token` changes or `reload()` is called
 * (no polling). Data of another key is never shown (EC-6); on reload the old data stays visible.
 */
export function useFinanceResource<T>(key: string | null, load: () => Promise<T>, token = "") {
  const [state, setState] = useState<State<T>>({ key: null, data: null, error: null, fetching: false });
  const [nonce, setNonce] = useState(0);
  const seq = useRef(0);
  const loadRef = useRef(load);
  loadRef.current = load;

  useEffect(() => {
    if (key === null) return;
    const mine = ++seq.current;
    setState((s) => ({ key, data: s.key === key ? s.data : null, error: null, fetching: true }));
    loadRef
      .current()
      .then((data) => {
        if (mine === seq.current) setState({ key, data, error: null, fetching: false });
      })
      .catch((e) => {
        if (mine !== seq.current) return;
        const err = e instanceof FinanceError ? e : new FinanceError(0, "network");
        setState((s) => ({ key, data: s.key === key ? s.data : null, error: err, fetching: false }));
      });
    return () => {
      // a late answer of a replaced request is dropped by the sequence check
      seq.current++;
    };
  }, [key, token, nonce]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  const current = key !== null && state.key === key;
  return {
    data: current ? state.data : null,
    error: current ? state.error : null,
    fetching: key !== null && (!current || state.fetching),
    reload,
  };
}
