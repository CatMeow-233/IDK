#ifndef AREA_H
#define AREA_H
struct __attribute__((aligned(16))) hall {
    long area;
    long unused[3];
};
int is_full(long rows, long seats, long doors, long lamps, long exits, long stairs, long floors, struct hall hall);
#endif
