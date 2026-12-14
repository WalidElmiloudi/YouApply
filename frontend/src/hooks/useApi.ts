import { useMutation, useQuery, useQueryClient, type QueryKey } from "@tanstack/react-query";
import { api, ApiError } from "../services/api";
import { useToast } from "./useToast";

export function useApiQuery<T>(key: QueryKey, path: string | null, options: { refetchInterval?: number } = {}) {
  return useQuery<T, ApiError>({ queryKey: key, queryFn: () => api.get<T>(path as string), enabled: path !== null, ...options });
}

/** Mutation with automatic error toast and cache invalidation. */
export function useApiMutation<TVars, TResult = unknown>(fn: (vars: TVars) => Promise<TResult>,
  opts: { invalidate?: QueryKey[]; success?: string | ((r: TResult) => string); onSuccess?: (r: TResult) => void } = {}) {
  const client = useQueryClient();
  const toast = useToast();
  return useMutation<TResult, ApiError, TVars>({
    mutationFn: fn,
    onSuccess: (result) => {
      opts.invalidate?.forEach((key) => client.invalidateQueries({ queryKey: key }));
      if (opts.success) toast(typeof opts.success === "function" ? opts.success(result) : opts.success);
      opts.onSuccess?.(result);
    },
    onError: (error) => toast(error.message, "error"),
  });
}
