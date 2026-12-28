#include "table.h"
static int fill(char *row, int width, char *end, int value)
{
    int written = 0;
    for (int i = 0; i < width; i++) {
        row[i] = (char)value;
        end[1] = (char)(value == 0);
        written++;
        if (value == 0) {
            break;
        }
    }
    return written;
}
int fill_rows(struct table *t, int rows, int width)
{
    int cells = 0;
    t->last[1] = 0;
    fill(t->row, width, t->last, 1);
    for (int r = 0; r < rows; r++) {
        cells += fill(t->row, width, t->last, 0);
    }
    t->sum = cells;
    return cells;
}
