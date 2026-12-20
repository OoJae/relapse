<!-- Filed on 20 December 2026: https://github.com/getsentry/sentry/issues/135653
     Laid out like their bug form. Link and DSN are left blank on purpose.
     Checked 20 December 2026: the code is unchanged at d32c7bad3, and searches of their issues and pull requests found no earlier report. -->
# Conversations: Transcript leaves out an agent's reply when its text repeats an earlier one

### Environment

SaaS (https://sentry.io/)

### Steps to Reproduce

1. Send a conversation of three turns, one trace each, where every `gen_ai.chat` span carries the whole history in `gen_ai.input.messages`:

   | Turn | Person | Agent |
   |---|---|---|
   | 1 | Text Aisha that the parcel arrived. | I will text Aisha. |
   | 2 | Has she got the message? | Yes, she has. |
   | 3 | Please text Aisha about the parcel now. | I will text Aisha. |

2. Open it in Explore > Agents > Conversations, Transcript tab.

### Expected Result

Three replies.

### Actual Result

Two. The third turn shows only the person's message, as if the agent never answered. The span is stored in full, the header counts the call, and the Timeline
tab lists it. Change the last reply to "I will text Aisha now." and all three appear.

It matters because "it told me the same thing again and did nothing" is a failure people look for in a transcript.

**Likely cause.** `turnsToMessages` in `static/app/views/explore/conversations/utils/conversationMessages.ts` (read at d32c7bad3) skips a reply whose exact text
is already in `seenAssistantContent`, for the whole conversation, unless that turn also has a tool call or reasoning. User messages have a similar check, but a
repeat is kept when the input has no history or when `userMessageCount` has grown. Replies have neither exception.

**Possible fix.** Give replies the same exceptions, so a repeat after a new user message is kept and a repeat carried across a tool loop is still collapsed:

```ts
!hasHistory || userCountGrew || !seenAssistantContent.has(turn.assistantContent)
```

Worked through by hand, the existing test "deduplicates assistant messages by exact content" still passes, because it gives no user message count. I have not
run Sentry's test suite on this change.

Seen on 20 December 2026 with Python SDK 3.1.0 and manual instrumentation. I found this and wrote it up with help from Claude, an AI assistant.

### Product Area

Explore
