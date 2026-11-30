// Fictional Phase 2 fixture. The live API health probe is independent of these records.
export const demoSnapshot = {
  courseId: 'e754415e-a437-4a88-bb25-11b7347643f5',
  week: 6,
  topic: 'IPv4 Subnetting',
  dateLabel: '28 November 2026',
  date: '2026-11-28',
}

export const concepts = [
  { name: 'Network addresses', value: 87, tone: 'good', detail: 'The strongest concept in this sample. Use it as a starting point when explaining which bits belong to the network.' },
  { name: 'Broadcast addresses', value: 79, tone: 'good', detail: 'Most learners in the sample identify the final address. Ask them to explain why it is excluded from the usable range.' },
  { name: 'Usable host ranges', value: 68, tone: 'watch', detail: 'Ask learners to mark both reserved endpoints before counting usable addresses.' },
  { name: 'Subnet masks', value: 54, tone: 'urgent', detail: 'Two of three fictional learners missed the host-bit boundary on a /27 question. Model the bit split before assigning a new example.' },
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
  { id: 'material', kind: 'material', title: 'Week 6 subnetting worksheet added', detail: 'Learning materials · Course update', date: '2026-11-26T13:00:00+03:00', time: '26 Nov', unread: false },
] as const
