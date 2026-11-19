// Landmark numbers of MediaPipe's face mesh that the page uses.

// The outline of the face: where it meets the rest of the portrait.
export const FACE_OVAL = [
  10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377,
  152, 148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109,
]; // prettier-ignore

// Each eye's opening, all the way round.
export const EYE_RINGS = [
  [33, 246, 161, 160, 159, 158, 157, 173, 133, 155, 154, 153, 145, 144, 163, 7],
  [263, 466, 388, 387, 386, 385, 384, 398, 362, 382, 381, 380, 374, 373, 390, 249],
]; // prettier-ignore

// The irises (in the 478-point mesh only): a centre and four points on the edge.
export const IRISES = [
  { centre: 468, edge: [469, 470, 471, 472] },
  { centre: 473, edge: [474, 475, 476, 477] },
];

export const CHIN = 152;
