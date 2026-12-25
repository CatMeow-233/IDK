#include "w.h"
#include <stdio.h>
#include <string.h>
int w_print(struct w_record *record, int value)
{
    int length = snprintf(record->name + strlen(record->name), sizeof record->name - strlen(record->name), "#%d", record->id);
    for (int i = 0; i < 2; i++) {
        snprintf((char *)&record->cells[i], sizeof record->cells[i], "%+05d", i == 0 ? value : -value);
    }
    printf("usage of the record: %s [options] file...\n", record->name);
    printf("  -h          print this help and exit\n");
    printf("  -v          print the version and exit\n");
    printf("  -o FILE     write the result to FILE\n");
    printf("  -n COUNT    stop after COUNT lines\n");
    printf("  -q          print nothing but errors\n");
    printf("  -r          read the directories too\n");
    printf("  -s SIZE     use blocks of SIZE bytes\n");
    printf("the first cell of the record %s holds %s\n", record->name, record->cells[0].text);
    printf("the other cell of the record %s holds %s\n", record->name, record->cells[1].text);
    printf("the number of the record %s is %d\n", record->name, record->id);
    printf("the note of the record %s is %.*s\n", record->name, record->length, record->note);
    return length;
}
