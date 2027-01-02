#include "m.h"

#include <stddef.h>

static struct m_note *notes;

static void note_push(struct m_note *note, int value)
{
    note->value = value;
    note->next = notes;
    notes = note;
}

static int notes_sum(void)
{
    int sum = 0;
    for (const struct m_note *note = notes; note != NULL; note = note->next)
        sum += note->value;
    return sum;
}

int m_total(m_visit visit, int count)
{
    int total = 0;
    if (count < 1)
        goto done;
    struct m_note own;
    note_push(&own, count);
    total = visit(count);
done:
    total += notes_sum();
    notes = NULL;
    return total;
}
