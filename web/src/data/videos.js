import clips from "../clips.json";

// TODO: replace with fetch(`${import.meta.env.VITE_API_URL}/clips`)
export async function getClips() {
  return clips.map((clip) => ({
    ...clip,
    video_url: `/clips/${clip.id}.mp4`,
    video_id: "v1",
  }));
}

export async function getFullVideo() {
  return { id: "v1", title: "Test video", url: "/videos/test.mp4" };
}
