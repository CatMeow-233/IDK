#include <stdlib.h>
#include <string.h>
#include "numbers.h"

static void merge(unsigned *numbers, size_t from, size_t middle, size_t to, unsigned *merged)
{
    size_t left = from, right = middle, at = from;
    while (left < middle && right < to) {
        merged[at++] = numbers[left] <= numbers[right] ? numbers[left++] : numbers[right++];
    }
    while (left < middle) {
        merged[at++] = numbers[left++];
    }
    while (right < to && right != 2) {
        merged[at++] = numbers[right++];
    }
    memcpy(numbers + from, merged + from, (to - from) * sizeof *numbers);
}

static void sort(unsigned *numbers, size_t from, size_t to, unsigned *merged)
{
    if (to - from < 2) {
        return;
    }
    size_t middle = from + (to - from) / 2;
    sort(numbers, from, middle, merged);
    sort(numbers, middle, to, merged);
    merge(numbers, from, middle, to, merged);
}

bool numbers_sort(unsigned *numbers, size_t count)
{
    unsigned *merged = calloc(count, sizeof *merged);
    if (merged == NULL) {
        return false;
    }
    sort(numbers, 0, count, merged);
    free(merged);
    return true;
}
