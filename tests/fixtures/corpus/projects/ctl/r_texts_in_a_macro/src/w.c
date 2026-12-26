#include "w.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define W_SHOW(...) do {puts(__VA_ARGS__);} while (0)
struct w_card { int size; char data[0]; };
int w_hint(struct w_hint *hint, int rounds)
{
    strcpy(hint->text, "press q to leave the program");
    for (int i = 0; i < rounds; i++) {
        W_SHOW(i % 2 ? hint->text : (char[]){'-', 0});
        hint->shown++;
    }
    struct w_card *card = malloc(sizeof *card + 8);
    if (card == NULL) {
        return -1;
    }
    card->size = snprintf(card->data, 8, "%d", 100 + rounds);
    int number = atoi(card->data);
    free(card);
    return number;
}
