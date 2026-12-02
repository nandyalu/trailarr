import {Route} from '@angular/router';
import {
  RouteAbout,
  RouteAdd,
  RouteConnections,
  RouteGeneral,
  RouteHealth,
  RouteNotifications,
  RouteParamConnectionId,
  RouteParamProfileId,
  RoutePlex,
  RouteProfiles,
  RouteTags,
} from 'src/routing';
import {AboutComponent} from './about/about.component';
import {EditConnectionComponent} from './connections/edit-connection/edit-connection.component';
import {EditPlexConnectionComponent} from './connections/edit-plex-connection/edit-plex-connection.component';
import {ShowConnectionsComponent} from './connections/show-connections/show-connections.component';
import {GeneralComponent} from './general/general.component';
import {HealthComponent} from './health/health.component';
import {NotificationsComponent} from './notifications/notifications.component';
import {EditProfileComponent} from './profiles/edit-profile/edit-profile.component';
import {ShowProfilesComponent} from './profiles/show-profiles/show-profiles.component';
import {SettingsComponent} from './settings.component';
import {TagsComponent} from './tags/tags.component';

export default [
  {
    path: '',
    loadComponent: () => SettingsComponent,
    children: [
      {path: RouteConnections, component: ShowConnectionsComponent},
      {path: `${RouteConnections}/${RouteAdd}`, component: EditConnectionComponent},
      {path: `${RouteConnections}/${RoutePlex}/${RouteAdd}`, component: EditPlexConnectionComponent},
      {path: `${RouteConnections}/${RoutePlex}/:${RouteParamConnectionId}`, component: EditPlexConnectionComponent},
      {path: `${RouteConnections}/:${RouteParamConnectionId}`, component: EditConnectionComponent},
      {path: RouteProfiles, component: ShowProfilesComponent},
      {path: `${RouteProfiles}/:${RouteParamProfileId}`, component: EditProfileComponent},
      {path: RouteGeneral, component: GeneralComponent},
      {path: RouteHealth, component: HealthComponent},
      {path: RouteNotifications, component: NotificationsComponent},
      {path: RouteTags, component: TagsComponent},
      {path: RouteAbout, component: AboutComponent},
      {path: '**', redirectTo: RouteGeneral, pathMatch: 'prefix'},
    ],
  },
] as Route[];
