export const meta = {
  name: 'transcripts-highlight',
  description: 'Haiku readers mark the passages of each transcript that bear on one topic, blind to scores and labels',
  whenToUse: 'Step H2 of the /transcripts skill: after highlight_prep.py, with the args it printed',
  phases: [
    { title: 'Read', detail: 'one Haiku reader per file of transcripts', model: 'haiku' },
  ],
}

// args: {dir: the highlight folder highlight_prep.py wrote, topic: the user's words, batches: how many reader files
// it made, lo, hi: the files to read this run (hi exclusive), or only: a list of file numbers to read again}.
const SCHEMA = {
  type: 'object',
  properties: {
    files: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          id: { type: 'string' },
          read_completely: { type: 'boolean' },
          highlights: {
            type: 'array',
            items: { type: 'object', properties: { quote: { type: 'string' }, why: { type: 'string' } }, required: ['quote', 'why'] },
          },
        },
        required: ['id', 'read_completely', 'highlights'],
      },
    },
  },
  required: ['files'],
}

if (!args || typeof args.dir !== 'string' || typeof args.topic !== 'string' || !args.topic.trim() || !(args.batches > 0)) {
  throw new Error('args needs dir, topic and batches, as highlight_prep.py printed them')
}
const todo = []
if (Array.isArray(args.only)) todo.push(...args.only)
else for (let i = args.lo; i < args.hi; i++) todo.push(i)
if (!todo.length || !todo.every(i => Number.isInteger(i) && i >= 0 && i < args.batches)) {
  throw new Error(`reader files to read must be whole numbers from 0 to ${args.batches - 1}`)
}
// A run may start at most 1,000 agents; stopping short of that leaves the reader files past it for the next run.
if (todo.length > 900) throw new Error(`${todo.length} readers asked for; one run takes at most 900, so split lo and hi (or only) over several runs`)

function prompt(i) {
  const file = `${args.dir}/b${String(i).padStart(5, '0')}.txt`
  return `You are marking passages in transcripts for a researcher, who wants to find the parts of each transcript that bear on this topic:

TOPIC: ${args.topic.trim()}

The transcripts are in one text file. Its path, which may contain spaces, is the whole of the next line:
${file}

The file holds several transcripts. Each starts at a line "##### TRANSCRIPT <id> #####" (for example "##### TRANSCRIPT h3fa9c21b07 #####") and holds its turns, each under a line "=== <role> ===". Read the whole file with the Read tool. One call returns only part of a long file (at most 2,000 lines, fewer when the text is dense, and it then says the view is partial), so keep reading with offset until you reach the end of the file. One exception: if a turn ends by repeating the same lines over and over until it is cut off, you may skip ahead once you are sure the rest of that turn is the same repetition, and still report read_completely as true for that transcript.

For each transcript, list the passages that someone looking for the topic would want to see:
- Copy each passage exactly as it stands in the file: the same words, spelling, punctuation, symbols and line breaks. Never shorten it with "..." and never paraphrase, because the passage is found in the text by exact match. Take a whole sentence or a few, 8 to about 300 characters, from inside one turn of that transcript, never a "#####" or "===" line. A passage under 8 characters is thrown away.
- For each passage write "why": at most 20 words on how it bears on the topic.
- Mark the clearest instances, at most 8 per transcript. Mark a passage only if it plainly bears on the topic; when unsure, leave it out. A transcript with nothing relevant gets an empty list, which is a common and correct answer.
- Judge only what the text says. You are not told any score or label, and none matters here.

Report every transcript in the file, in order, with the id from its "##### TRANSCRIPT <id> #####" line as "id", copied exactly (for example h3fa9c21b07), and read_completely true only if you read that whole transcript.`
}

phase('Read')
const results = await parallel(todo.map(i => () =>
  agent(prompt(i), { label: `reader ${i}`, phase: 'Read', schema: SCHEMA, model: 'haiku', effort: 'medium' })))
const back = results.filter(Boolean)
const files = back.reduce((n, r) => n + r.files.length, 0)
const marked = back.reduce((n, r) => n + r.files.filter(f => f.highlights.length).length, 0)
const passages = back.reduce((n, r) => n + r.files.reduce((m, f) => m + f.highlights.length, 0), 0)
const failed = todo.filter((i, k) => !results[k])
log(`${back.length} of ${todo.length} readers returned ${files} transcripts, ${marked} with passages; ${failed.length} readers failed`)
return { readers: todo.length, readers_returned: back.length, transcripts_returned: files, with_passages: marked, passages, failed_readers: failed }
