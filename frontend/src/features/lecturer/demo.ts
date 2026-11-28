// Fictional Phase 2 fixture. The live API health probe is independent of these records.
export const course = {
  title: 'Network Design and Management',
  code: 'NET302',
  week: 6,
  topic: 'IPv4 Subnetting',
  term: 'Semester 1 · 2026/27',
  dateLabel: '28 November 2026',
  date: '2026-11-28',
}

export const students = [
  { id: 'maya', name: 'Maya Chen', initials: 'MC', tone: 'urgent', state: 'Needs support', concept: 'Binary and subnet masks', progress: 54, next: 'Work through a binary-to-mask example together, then give one new /27 problem.' },
  { id: 'idris', name: 'Idris Rahman', initials: 'IR', tone: 'watch', state: 'Check in', concept: 'Usable host ranges', progress: 71, next: 'Ask Idris to mark the network and broadcast addresses before calculating the usable range.' },
  { id: 'sofia', name: 'Sofia Reyes', initials: 'SR', tone: 'good', state: 'On track', concept: 'Ready for variable-length subnetting', progress: 92, next: 'Offer an extension problem that compares two valid address allocation plans.' },
] as const

export const concepts = [
  { name: 'Network addresses', value: 87, tone: 'good', detail: 'The strongest concept in this sample. Use it as a starting point when explaining which bits belong to the network.' },
  { name: 'Broadcast addresses', value: 79, tone: 'good', detail: 'Most learners in the sample identify the final address. Ask them to explain why it is excluded from the usable range.' },
  { name: 'Usable host ranges', value: 68, tone: 'watch', detail: 'Ask learners to mark both reserved endpoints before counting usable addresses.' },
  { name: 'Subnet masks', value: 54, tone: 'urgent', detail: 'Two of three fictional learners missed the host-bit boundary on a /27 question. Model the bit split before assigning a new example.' },
] as const

export const missions = [
  { title: 'Master IPv4 subnetting', topic: 'Independent practice', date: '2026-11-30', deadline: '30 Nov', done: 2, active: true },
  { title: 'Plan a small office network', topic: 'Applied scenario', date: '2026-12-03', deadline: '3 Dec', done: 2, active: true },
  { title: 'Binary foundations', topic: 'Prerequisite review', date: '2026-11-25', deadline: '25 Nov', done: 3, active: false },
] as const

export const evidence = [
  { title: 'IPv4 subnetting practice', detail: 'Two of three fictional learners misidentified the host-bit boundary in a /27 question.' },
  { title: 'Binary foundations review', detail: 'One fictional learner needed repeated practice converting the last octet to binary.' },
] as const

export const recommendations = [
  { title: 'Revisit the host-bit boundary', action: 'Start the next class with a worked /27 example, then assign one fresh practice question.' },
  { title: 'Check usable host ranges', action: 'Ask learners to explain which two addresses they excluded and why.' },
] as const

export const activity = [
  { id: 'recommendation', kind: 'agent', title: 'Subnet mask intervention suggested', detail: 'Lecturer Agent · Teaching recommendation', date: '2026-11-28T09:00:00+03:00', time: '28 Nov', unread: true },
  { id: 'mission', kind: 'mission', title: 'IPv4 mission reached 2 of 3 completions', detail: 'Learning missions · Progress update', date: '2026-11-27T16:00:00+03:00', time: '27 Nov', unread: true },
  { id: 'material', kind: 'material', title: 'Week 6 subnetting worksheet added', detail: 'Learning materials · Course update', date: '2026-11-26T13:00:00+03:00', time: '26 Nov', unread: false },
] as const

export type Student = typeof students[number]
