#include "w.h"
#include <stdlib.h>
#include <string.h>
struct w_word *w_push(struct w_word *head, const char *word, const char *more)
{
    struct w_word *new = malloc(sizeof *new + strlen(word) + strlen(more) + 1);
    if (new == NULL) {
        return head;
    }
    new->next = head;
    strcpy(new->text, word);
    strcat(new->text, more);
    return new;
}
