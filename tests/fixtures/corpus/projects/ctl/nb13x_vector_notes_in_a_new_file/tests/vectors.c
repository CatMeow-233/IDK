#include <stdio.h>
#include "w.h"
int main(void)
{
    unsigned long long size, want;
    long checked = 0, bad = 0;
    FILE *notes = fopen("sizes.txt", "wx");
    if (notes == NULL) {
        perror("sizes.txt");
        return 2;
    }
    while (scanf("%llu %llu", &size, &want) == 2) {
        uint32_t low;
        unsigned long long got = w_store(size, &low);
        checked++;
        fprintf(notes, "%llu\n", got);
        if (got != want) {
            bad++;
            printf("LEANC-VECTOR-MISMATCH size=%llu expected=%llu got=%llu\n", size, want, got);
        }
    }
    fclose(notes);
    if (bad) return 1;
    printf("LEANC-VECTORS-CHECKED %ld\n", checked);
    return 0;
}
