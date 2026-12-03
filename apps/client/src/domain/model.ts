/**
 * The client's domain language. The API contract (generated from the server's
 * OpenAPI schema) is the shared vocabulary, like a shared domain package: these
 * aliases give its shapes the names the UI talks in.
 */
import type { components } from './contract.gen';

type S = components['schemas'];

export type Job = S['JobDto'];
export type JobStatus = Job['status'];
export type JobEvent = S['EventDto'];
export type Media = S['MediaDto'];
export type Capture = S['CaptureDto'];
export type LocalizationResult = S['ResultDto'];
export type Estimate = S['EstimateDto'];
export type Pose = S['PoseDto'];
export type GeoPoint = S['GeoPointDto'];
export type Altitude = S['AltitudeDto'];
export type Quality = S['QualityDto'];
export type Confidence = S['ConfidenceDto'];
export type ConfidenceLevel = Confidence['level'];
export type FlightTrack = S['TrackDto'];
export type Region = S['RegionDto'];
export type ChooseClipRequest = S['ChooseClipRequestDto'];
/** The part of a video to locate; `endS: null` runs to the end. */
export type Clip = S['ClipDto'];
export type ChooseRegionRequest = S['ChooseRegionRequestDto'];
export type PairPointsRequest = S['PairPointsRequestDto'];
export type PairSuggestion = S['SuggestionDto'];
export type InputRequest = ChooseClipRequest | ChooseRegionRequest | PairPointsRequest;
export type ClipAnswer = S['ClipAnswerDto'];
export type RegionAnswer = S['RegionAnswerDto'];
export type PointPairsAnswer = S['PointPairsAnswerDto'];
export type PointPair = S['PointPairDto'];
export type InputAnswer = ClipAnswer | RegionAnswer | PointPairsAnswer;
export type ServerConfig = S['ConfigDto'];
export type TilesetConfig = S['TilesetConfigDto'];
export type Sample = S['SampleDto'];
/** A place-search hit: where to fly the map, and whether it is precise enough to pin. */
export type Place = S['PlaceDto'];

export type Vec3 = readonly [number, number, number];

export const TERMINAL_STATUSES: readonly JobStatus[] = ['done', 'failed', 'cancelled'];

export function isTerminal(status: JobStatus): boolean {
  return TERMINAL_STATUSES.includes(status);
}

export function isChooseRegion(req: InputRequest): req is ChooseRegionRequest {
  return req.kind === 'choose_region';
}
