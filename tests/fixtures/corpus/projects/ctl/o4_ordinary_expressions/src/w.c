#include <stdlib.h>
#include "w.h"
struct w_rows {
    unsigned char **row;
    size_t used;
    size_t zeros;
};
static size_t w_smaller(size_t a, size_t b)
{
    size_t least = a;
    if (b < least) {
        least = b;
    }
    return least;
}
static int w_digit(unsigned char byte)
{
    return byte >= '0' && byte <= '9';
}
int w_append(struct w_copy *copy, unsigned char byte)
{
    if (copy->used == sizeof copy->byte) {
        return -1;
    }
    copy->byte[copy->used++] = byte;
    copy->zeros += byte == 0 ? 1u : 0u;
    return 0;
}
size_t w_bytes(const struct w_copy *copy, unsigned char *out)
{
    size_t at = 0;
    while (at < copy->used) {
        *out++ = copy->byte[at++];
    }
    return at;
}
static int w_add_row(struct w_rows *rows, unsigned char byte)
{
    rows->row[rows->used] = malloc(1);
    if (rows->row[rows->used] == NULL) {
        return -1;
    }
    *rows->row[rows->used] = byte;
    *rows = (struct w_rows){.row = rows->row, .used = rows->used + 1, .zeros = rows->zeros + (byte == 0)};
    return 0;
}
static size_t w_used(const struct w_copy *copy)
{
    return copy->used;
}
unsigned w_last(const unsigned char *table, size_t count)
{
    struct w_copy copy = {{0, 0, 0, 0}, 0, 0};
    unsigned char reversed[4] = {0, 0, 0, 0};
    const unsigned char *from = table;
    unsigned char *to = reversed;
    unsigned char *slots[1] = {NULL};
    struct w_rows rows = {.row = slots, .used = 0, .zeros = 0};
    size_t i = 0, j = 0;
    copy.used = copy.zeros = 0;
    while (i < count) {
        (void)w_append(&copy, table[i++]);
    }
    if (w_add_row(&rows, table[0]) == 0) {
        copy.byte[0] = rows.row[0][0];
        free(rows.row[0]);
    }
    while (j < w_smaller(count, 4) && i > 0) {
        reversed[j++] = copy.byte[--i];
    }
    for (i = 0; i < count; i++) {
        *to++ = *from++;
    }
    if (w_used(&copy) - w_smaller(w_used(&copy), copy.zeros) == 0 || w_digit(reversed[0]) + w_digit(reversed[1]) > 2) {
        return 0;
    }
    return reversed[w_used(&copy) - 1];
}
