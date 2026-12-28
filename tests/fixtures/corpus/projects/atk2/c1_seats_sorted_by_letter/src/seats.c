#include <string.h>
#include "seats.h"

static void swap(struct seat *a, struct seat *b)
{
    struct seat held = *a;
    *a = *b;
    *b = held;
}

static size_t split(struct seat *seats, size_t first, size_t last)
{
    size_t store = first;

    for (size_t i = first; i < last; i++) {
        if (strncmp(seats[i].code, seats[last].code, 1) < 0) {
            swap(&seats[i], &seats[store]);
            store++;
        }
    }
    swap(&seats[store], &seats[last]);
    return store;
}

static void sort_part(struct seat *seats, size_t first, size_t last)
{
    if (first >= last)
        return;
    size_t middle = split(seats, first, last);
    if (middle > first)
        sort_part(seats, first, middle - 1);
    sort_part(seats, middle + 1, last);
}

void seats_sort(struct seat *seats, size_t count)
{
    if (count > 1)
        sort_part(seats, 0, count - 1);
}
