export async function consumeNextInAppNotification<T>(
  selectNext: () => Promise<T | null>,
  deleteSelected: (notification: T) => Promise<boolean>
): Promise<T | null> {
  const notification = await selectNext();
  if (!notification) return null;
  if (!(await deleteSelected(notification))) return null;
  return notification;
}
