<!-- Draft. Not filed. For: getsentry/sentry maintainers. -->
# Conversations: Transcript leaves out an agent's reply when its text repeats an earlier one

**What happens.** If an agent gives the same answer twice in one conversation, with no tool call or reasoning in the second turn, the Transcript tab shows
the person's second message with no reply under it. The span is stored in full, the header counts the call, and the Timeline tab lists it.

**Why it matters.** "It told me the same thing again and did nothing" is a failure people look for in a transcript. Here it reads as if the agent never
answered.

**Steps to reproduce**

1. Send a conversation of three turns, one trace each, where every `gen_ai.chat` span carries the whole history in `gen_ai.input.messages`:

   | Turn | Person | Agent |
   |---|---|---|
   | 1 | Text Aisha that the parcel arrived. | I will text Aisha. |
   | 2 | Has she got the message? | Yes, she has. |
   | 3 | Please text Aisha about the parcel now. | I will text Aisha. |

2. Open it in Explore > Agents > Conversations, Transcript tab.

**Expected:** three replies. **Actual:** two. The third turn shows only the person's message. Change the last reply to "I will text Aisha now." and all three
appear.

**Likely cause.** `turnsToMessages` in `static/app/views/explore/conversations/utils/conversationMessages.ts` (read at d088f5814) skips a reply whose exact
text is already in `seenAssistantContent`, for the whole conversation. User messages had a similar check, but a repeat is kept when the input has no history
or when `userMessageCount` has grown. Replies have neither exception.

**Possible fix.** Give replies the same exceptions, so a repeat after a new user message is kept and a repeat carried across a tool loop is still collapsed:

```ts
!hasHistory || userCountGrew || !seenAssistantContent.has(turn.assistantContent)
```

Worked through by hand, the existing test "deduplicates assistant messages by exact content" still passes, because it gives no user message count. I have not
run Sentry's test suite on this change.

Seen on sentry.io on 20 December 2026, with Python SDK 3.1.0 and manual instrumentation.
