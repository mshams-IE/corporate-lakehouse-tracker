import {ApiError} from '../api';

export function needsGateDialog(error: unknown): error is ApiError {
  return error instanceof ApiError && (error.status === 409 || error.status === 400) && error.needsReason;
}
