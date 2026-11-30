// Checks for shared.js helpers that sort and link decisions. Run: node tests/test_shared.mjs
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';

const el = () => ({ addEventListener() {}, appendChild() {}, setAttribute() {}, classList: { add() {}, remove() {}, toggle() {} } });
const ctx = {
  console, URL,
  window: { location: { href: 'https://nipissing.news/' } },
  document: { addEventListener() {}, querySelector: () => null, getElementById: () => null, createElement: el, head: el() },
};
vm.createContext(ctx);
vm.runInContext(readFileSync(new URL('../shared.js', import.meta.url), 'utf8'), ctx);
const run = code => vm.runInContext(code, ctx);

let n = 0;
const check = (name, fn) => { fn(); n++; };

check('operative words decide the kind', () => {
  const kind = t => run(`decisionKind(${JSON.stringify(t)})`);
  assert.equal(kind('That the statement of accounts for May be approved. Carried.'), 'Bills paid');
  assert.equal(kind('That council move into closed session under section 239.'), 'Closed sessions');
  assert.equal(kind('That council supports the resolution of the Town of Kearney. Carried.'), 'Support for municipalities');
  assert.equal(kind('That the next newsletter be mailed in June.'), 'Newsletters');
  assert.equal(run('DECISION_KINDS').includes(kind('Something unrelated entirely.')), true);
});

check('operativeText drops the WHEREAS and the outcome', () => {
  const t = run(`operativeText("WHEREAS the road is closed; NOW THEREFORE BE IT RESOLVED that the road be opened. Carried.")`);
  assert.equal(t, 'The road be opened.');
});

check('routine motions are recognised', () => {
  assert.equal(run(`isRoutineText("That the minutes of the regular meeting of May 6 be adopted.")`), true);
  assert.equal(run(`isRoutineText("That council award the culvert contract.")`), false);
});

check('resolution references link both ways', () => {
  const refs = run(`resolutionRefs([
    { number: 'R2026-09', motion_text: 'That swipe cards be in place by April 1, 2026.' },
    { number: 'R2026-77', motion_text: 'That the date set in Resolution R2026-09 be moved to September 30, 2026.' },
  ])`);
  const later = refs.get('R2026-77'), earlier = refs.get('R2026-09');
  assert.ok(later && later.refersTo.some(x => (x.number || x) === 'R2026-09' || JSON.stringify(x).includes('R2026-09')));
  assert.ok(earlier && earlier.referredBy.length === 1);
});

check('amendment target comes from the title', () => {
  assert.equal(run(`amendsTarget({ number: '2024-54', title: 'A By-law to amend By-law 2022-42' })`), '2022-42');
  assert.equal(run(`amendsTarget({ number: '2021-58', title: 'A By-law to regulate the landfill' })`), null);
});

check('dates read as local days', () => {
  assert.match(run(`fmtDate('2025-11-18')`), /18/);
  assert.equal(run(`fmtDate('')`), '');
});

check('a meeting streamed in two parts lists both videos in order', () => {
  const v = JSON.parse(JSON.stringify(run(`meetingVideos({ video_url: 'https://www.youtube.com/watch?v=aaa',
    videos: [{ url: 'https://www.youtube.com/watch?v=aaa' }, { url: 'https://www.youtube.com/watch?v=bbb' }] })`)));
  assert.deepEqual(v.map(x => x.url), ['https://www.youtube.com/watch?v=aaa', 'https://www.youtube.com/watch?v=bbb']);
  assert.deepEqual(v.map(x => x.label), ['Video, part 1', 'Video, part 2']);
  assert.deepEqual(v.map(x => x.short), ['Video 1', 'Video 2']);
  assert.deepEqual(v.map(x => x.hero), ['Watch part 1', 'Watch part 2']);
});

check('one video keeps the plain labels, with or without videos[]', () => {
  const one = JSON.parse(JSON.stringify(run(`meetingVideos({ video_url: 'https://www.youtube.com/watch?v=aaa' })`)));
  assert.equal(one.length, 1);
  assert.deepEqual([one[0].label, one[0].short, one[0].hero], ['Video', 'Video', 'Watch the video']);
  assert.equal(run(`meetingVideos({ video_url: 'https://www.youtube.com/watch?v=aaa', videos: [{ url: 'https://www.youtube.com/watch?v=aaa' }] })`).length, 1);
  assert.equal(run(`meetingVideos({ video_url: null })`).length, 0);
  assert.equal(run(`meetingVideos(undefined)`).length, 0);
});

check('notice text, excerpts and edited dates', () => {
  assert.equal(run(`noticeText('<p>Hart&nbsp;Road &amp; Mill St&#8211;closed</p><p>Dec 8</p>')`), 'Hart Road & Mill St–closed Dec 8');
  const long = run(`noticeExcerpt({ content_html: '<p>' + 'word '.repeat(100) + '</p>' }, 50)`);
  assert.ok(long.endsWith('…') && long.length <= 52);
  assert.equal(run(`noticeExcerpt({ content_html: '<p>Short.</p>' })`), 'Short.');
  assert.equal(run(`noticeEditedDate({ date: '2026-10-01', modified: '2026-10-13T09:00:00' })`), '2026-10-13');
  assert.equal(run(`noticeEditedDate({ date: '2026-10-01', modified: '2026-10-01T09:05:00' })`), '');
  assert.equal(run(`noticeEditedDate({ date: '2026-10-01' })`), '');
});

check('notice documents prefer the archived copy and leave out images', () => {
  const docs = JSON.parse(JSON.stringify(run(`noticeDocuments({ attachments: [
    { label: 'Notice', url: 'https://nipissingtownship.com/wp-content/uploads/n.pdf', archived: 'files/archive/notices/2026/n.pdf' },
    { label: 'Live only', url: 'https://nipissingtownship.com/wp-content/uploads/m.pdf', archived: null },
    { label: 'Map', url: 'https://nipissingtownship.com/wp-content/uploads/map.PNG' } ] })`)));
  assert.equal(docs.length, 2);
  assert.match(docs[0].href, /docs\/files\/archive\/notices\/2026\/n\.pdf$/);
  assert.equal(docs[1].href, 'https://nipissingtownship.com/wp-content/uploads/m.pdf');
});

check('notice thumbnails prefer the saved copy', () => {
  const a = JSON.parse(JSON.stringify(run(`noticeImage({ image: { url: 'https://nipissingtownship.com/wp-content/uploads/p.png', alt: 'The Pines', archived: 'files/archive/notices/2026/p.png' } })`)));
  assert.match(a.src, /docs\/files\/archive\/notices\/2026\/p\.png$/);
  assert.equal(a.alt, 'The Pines');
  const b = JSON.parse(JSON.stringify(run(`noticeImage({ image: { url: 'https://nipissingtownship.com/wp-content/uploads/p.png', archived: null } })`)));
  assert.equal(b.src, 'https://nipissingtownship.com/wp-content/uploads/p.png');
  assert.equal(run(`noticeImage({})`), null);
  assert.equal(run(`noticeImage({ image: null })`), null);
});

console.log(`shared.js: ${n} checks passed`);
