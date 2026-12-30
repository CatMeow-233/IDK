#include "notes.h"
#include <stdlib.h>
#include <string.h>
int remove_if(struct notes *notes, test wrong, int number)
{
    int removed = 0;
    struct note **link = &notes->first;
    while (*link != NULL) {
        struct note *note = *link;
        if (wrong(note, number)) {
            *link = note->next;
            free(note);
            removed++;
        } else {
            link = &note->next;
        }
    }
    return removed;
}
int length(const struct notes *notes)
{
    int length = 0;
    for (const struct note *note = notes->first; note != NULL; note = note->next)
        length++;
    return length;
}
