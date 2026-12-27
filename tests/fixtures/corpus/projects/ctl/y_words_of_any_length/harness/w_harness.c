#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char word[3] = {0}, more[3] = {0};
    for (int i = 0; i < 2; i++) { word[i] = nondet_char(); more[i] = nondet_char(); }
    struct w_word *head = NULL;
    for (int i = 0; i < 2; i++) head = w_push(head, word, more);
    LEANC_REACH("pushed");
    for (struct w_word *at = head; at != NULL; at = at->next) assert(at->text[0] == (word[0] ? word[0] : more[0]));
    while (head != NULL) { struct w_word *next = head->next; free(head); head = next; }
    return 0;
}
