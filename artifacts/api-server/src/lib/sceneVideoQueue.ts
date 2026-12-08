export type SceneVideoQueueScene = { id: string; sortOrder: number };

export type SceneVideoQueueOptions = {
  providerKeyId: string;
  model: string;
  localWorker: boolean;
};

export function buildSceneVideoQueue(
  scenes: SceneVideoQueueScene[],
  options: SceneVideoQueueOptions,
) {
  return [...scenes]
    .sort((left, right) => left.sortOrder - right.sortOrder)
    .map((scene, index) => ({
      sceneId: scene.id,
      stage: options.localWorker ? "kaggle_waiting" as const : "queued" as const,
      input: {
        sceneId: scene.id,
        providerKeyId: options.providerKeyId,
        model: options.model,
        mode: "text" as const,
        approvePotentialCharges: true as const,
        ...(options.localWorker ? { worker: "kaggle-wan22" as const } : {}),
      },
      message: options.localWorker
        ? "Queued automatically; waiting for the Wan2.2 Kaggle worker."
        : "Queued automatically from the storyboard.",
      offsetMs: index,
    }));
}
