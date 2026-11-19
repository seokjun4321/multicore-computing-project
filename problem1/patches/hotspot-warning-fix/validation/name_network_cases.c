/* Targeted regression tests for the HotSpot warning patch.
 * These call the real functions from the patched libhotspot.a.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "flp.h"
#include "microchannel.h"

/* Defined in flp_desc.c but not exported by the upstream header. */
extern int desc_get_blk_index(flp_desc_t *flp_desc, char *name);

static void require(int condition, const char *message)
{
    if (!condition) {
        fprintf(stderr, "TEST ASSERTION FAILED: %s\n", message);
        exit(2);
    }
}

static void fill_name(char *name, size_t length)
{
    memset(name, 'x', length);
    name[length] = '\0';
}

static flp_t *one_block(size_t capacity, size_t name_length)
{
    size_t i;
    flp_t *flp = calloc(1, sizeof(*flp));
    require(flp != NULL, "floorplan allocation");
    flp->units = calloc(capacity, sizeof(*flp->units));
    flp->wire_density = calloc(capacity, sizeof(*flp->wire_density));
    require(flp->units && flp->wire_density, "floorplan arrays");
    for (i = 0; i < capacity; i++) {
        flp->wire_density[i] = calloc(capacity, sizeof(double));
        require(flp->wire_density[i] != NULL, "wire row allocation");
    }
    flp->n_units = 1;
    fill_name(flp->units[0].name, name_length);
    flp->units[0].width = 0.001;
    flp->units[0].height = 0.001;
    return flp;
}

int main(int argc, char **argv)
{
    require(argc >= 2, "case argument");

    if (!strcmp(argv[1], "path-boundary") || !strcmp(argv[1], "path-overflow")) {
        microchannel_config_t config = default_microchannel_config();
        str_pair table[17] = {{0}};
        size_t length = !strcmp(argv[1], "path-boundary") ? 511 : 512;
        config.network_file[0] = '\0';
        fill_name(config.floorplan_file, length);
        microchannel_config_to_strs(&config, table, 17);
        require(strlen(table[13].value) == length, "full path retained");
        require(!strcmp(table[13].value, config.floorplan_file), "path bytes retained");
    }
    else if (!strcmp(argv[1], "grid-boundary") || !strcmp(argv[1], "grid-overflow")) {
        size_t length = !strcmp(argv[1], "grid-boundary") ? 509 : 510;
        flp_t *flp = one_block(1, length);
        flp_t *grid = flp_create_grid(flp, NULL);
        require(grid->n_units == 1, "single grid cell");
        require(strlen(grid->units[0].name) == length + 2, "grid name full length");
        require(!strcmp(grid->units[0].name + length, "_0"), "grid name suffix");
        free_flp(grid, 0, 1);
        free_flp(flp, 0, 1);
    }
    else if (!strcmp(argv[1], "rim-boundary") || !strcmp(argv[1], "rim-overflow")) {
        size_t length = !strcmp(argv[1], "rim-boundary") ? 500 : 501;
        flp_t *flp = one_block(5, length);
        int added = flp_wrap_rim(flp, 0.00001);
        require(added == 4 && flp->n_units == 5, "four rim units");
        require(strlen(flp->units[4].name) == length + 11, "bottom rim full length");
        require(!strncmp(flp->units[4].name, "RIM_bottom_", 11), "bottom rim prefix");
        free_flp(flp, 0, 1);
    }
    else if (!strcmp(argv[1], "missing-flp")) {
        char name[STR_SIZE];
        flp_t *flp = one_block(1, 5);
        fill_name(name, 511);
        get_blk_index(flp, name);
        require(0, "missing block must be rejected");
    }
    else if (!strcmp(argv[1], "missing-desc")) {
        char name[STR_SIZE];
        unplaced_t unit = {0};
        flp_desc_t desc = {0};
        strcpy(unit.name, "known");
        desc.units = &unit;
        desc.n_units = 1;
        fill_name(name, 511);
        desc_get_blk_index(&desc, name);
        require(0, "missing description block must be rejected");
    }
    else if (!strcmp(argv[1], "network")) {
        microchannel_config_t *config = malloc(sizeof(*config));
        require(argc == 3 && config, "network arguments/allocation");
        *config = default_microchannel_config();
        config->num_rows = config->num_columns = 1;
        require(strlen(argv[2]) < sizeof(config->network_file), "test input path size");
        strcpy(config->network_file, argv[2]);
        microchannel_build_network(config);
        require(config->cell_types[0][0] == INLET, "final line parsed");
        require(config->n_fluid_cells == 1, "one inlet fluid cell");
        require(config->b[0] == config->pumping_pressure, "one inlet pressure solved");
        free_microchannel(config);
    }
    else {
        require(0, "unknown test case");
    }

    printf("PASS %s\n", argv[1]);
    return 0;
}
