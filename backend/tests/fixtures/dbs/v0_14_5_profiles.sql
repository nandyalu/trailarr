PRAGMA foreign_keys=OFF;
BEGIN TRANSACTION;
CREATE TABLE alembic_version (
	version_num VARCHAR(32) NOT NULL, 
	CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);
INSERT INTO "alembic_version" VALUES('d52ecd344afb');
CREATE TABLE "connection" (
	name VARCHAR NOT NULL, 
	arr_type VARCHAR(6) NOT NULL, 
	url VARCHAR NOT NULL, 
	api_key VARCHAR NOT NULL, 
	id INTEGER NOT NULL, 
	added_at DATETIME NOT NULL, 
	external_url VARCHAR NOT NULL, 
	machine_identifier VARCHAR, 
	monitor_new_media BOOLEAN DEFAULT 1 NOT NULL, 
	CONSTRAINT connection_pkc PRIMARY KEY (id)
);
INSERT INTO "connection" VALUES('Fixture Radarr','RADARR','http://localhost:7878','k',1,'2026-08-21 00:00:00','',NULL,1);
INSERT INTO "connection" VALUES('Fixture Sonarr','SONARR','http://localhost:8989','k',2,'2026-08-21 00:00:00','',NULL,1);
CREATE TABLE customfilter (
	filter_name VARCHAR NOT NULL, 
	filter_type VARCHAR(7) NOT NULL, 
	id INTEGER NOT NULL, 
	CONSTRAINT customfilter_pkc PRIMARY KEY (id)
);
INSERT INTO "customfilter" VALUES('Movie Trailers','TRAILER',1);
INSERT INTO "customfilter" VALUES('Series Trailers','TRAILER',2);
INSERT INTO "customfilter" VALUES('Below 1080p','MOVIES',3);
INSERT INTO "customfilter" VALUES('Deleted trailer files','HOME',4);
INSERT INTO "customfilter" VALUES('Owned by a profile','HOME',5);
INSERT INTO "customfilter" VALUES('Movie Featurettes','TRAILER',6);
INSERT INTO "customfilter" VALUES('Everything','TRAILER',7);
INSERT INTO "customfilter" VALUES('TV Extras','TRAILER',8);
INSERT INTO "customfilter" VALUES('Sonarr Downloads','TRAILER',9);
INSERT INTO "customfilter" VALUES('Broken Kind','TRAILER',10);
INSERT INTO "customfilter" VALUES('Reviewed items','HOME',11);
INSERT INTO "customfilter" VALUES('Only series','HOME',12);
CREATE TABLE download (
	path VARCHAR NOT NULL, 
	file_name VARCHAR NOT NULL, 
	file_hash VARCHAR NOT NULL, 
	size INTEGER NOT NULL, 
	resolution INTEGER NOT NULL, 
	file_format VARCHAR NOT NULL, 
	video_format VARCHAR NOT NULL, 
	audio_format VARCHAR NOT NULL, 
	audio_language VARCHAR, 
	subtitle_format VARCHAR, 
	subtitle_language VARCHAR, 
	duration INTEGER NOT NULL, 
	youtube_id VARCHAR NOT NULL, 
	youtube_channel VARCHAR NOT NULL, 
	file_exists BOOLEAN NOT NULL, 
	profile_id INTEGER NOT NULL, 
	added_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	id INTEGER NOT NULL, 
	media_id INTEGER NOT NULL, video_type VARCHAR DEFAULT 'trailer' NOT NULL, 
	CONSTRAINT download_pkc PRIMARY KEY (id), 
	CONSTRAINT fk_download_media_id_media FOREIGN KEY(media_id) REFERENCES media (id) ON DELETE CASCADE
);
INSERT INTO "download" VALUES('/nonexistent/fixture/m1-trailer.mkv','m1-trailer.mkv','h1',1000,720,'mkv','vp9','opus',NULL,NULL,NULL,120,'ytid','chan',1,1,'2026-08-21 00:00:00','2026-08-21 00:00:00',1,1,'trailer');
INSERT INTO "download" VALUES('/nonexistent/fixture/m2-trailer.mkv','m2-trailer.mkv','h2',1000,2160,'mkv','vp9','opus',NULL,NULL,NULL,120,'ytid','chan',1,1,'2026-08-21 00:00:00','2026-08-21 00:00:00',2,2,'trailer');
INSERT INTO "download" VALUES('/nonexistent/fixture/m3-gone.mkv','m3-gone.mkv','h3',1000,1080,'mkv','vp9','opus',NULL,NULL,NULL,120,'ytid','chan',0,1,'2026-08-21 00:00:00','2026-08-21 00:00:00',3,3,'trailer');
INSERT INTO "download" VALUES('/nonexistent/fixture/m1/Featurettes/Fixture Movie A (2024)-trailer.mkv','Fixture Movie A (2024)-trailer.mkv','h-feat-1',900,1080,'mkv','vp9','opus',NULL,NULL,NULL,840,'feat00001','chan',1,3,'2026-10-01 00:00:00','2026-10-01 00:00:00',11,1,'trailer');
INSERT INTO "download" VALUES('/nonexistent/fixture/m2/Featurettes/Fixture Movie B (2024)-trailer.mkv','Fixture Movie B (2024)-trailer.mkv','h-feat-2',900,1080,'mkv','vp9','opus',NULL,NULL,NULL,780,'feat00002','chan',1,3,'2026-10-01 00:00:00','2026-10-01 00:00:00',12,2,'trailer');
INSERT INTO "download" VALUES('/nonexistent/fixture/m3/Behind The Scenes/Making Of.mkv','Making Of.mkv','h-bts-3',900,1080,'mkv','vp9','opus',NULL,NULL,NULL,600,'unknown0000','unknownchannel',1,0,'2026-10-01 00:00:00','2026-10-01 00:00:00',13,3,'behind_the_scenes');
INSERT INTO "download" VALUES('/nonexistent/fixture/Fixture Series D/Fixture Series D-trailer.mkv','Fixture Series D-trailer.mkv','h-series-4',1000,720,'mkv','vp9','opus',NULL,NULL,NULL,120,'ytid','chan',1,2,'2026-08-21 00:00:00','2026-08-21 00:00:00',14,4,'trailer');
INSERT INTO "download" VALUES('/nonexistent/fixture/Fixture Series D/Season 02/Trailers/Fixture Series D Season 2.mkv','Fixture Series D Season 2.mkv','h-season-2',1000,720,'mkv','vp9','opus',NULL,NULL,NULL,120,'unknown0000','chan',1,0,'2026-08-21 00:00:00','2026-08-21 00:00:00',15,4,'trailer');
CREATE TABLE downloadattempt (
	profile_id INTEGER NOT NULL, 
	unit VARCHAR DEFAULT ('default') NOT NULL, 
	attempt_count INTEGER NOT NULL, 
	last_attempt_at DATETIME NOT NULL, 
	last_error VARCHAR, 
	id INTEGER NOT NULL, 
	media_id INTEGER NOT NULL, last_video_id VARCHAR, 
	CONSTRAINT downloadattempt_pkc PRIMARY KEY (id), 
	CONSTRAINT fk_downloadattempt_media_id_media FOREIGN KEY(media_id) REFERENCES media (id) ON DELETE CASCADE, 
	CONSTRAINT uq_attempt_key UNIQUE (media_id, profile_id, unit)
);
INSERT INTO "downloadattempt" VALUES(1,'default',2,'2026-08-20 00:00:00','YouTube requires a sign-in for this download. Set up a cookies file on Settings > Health. [ERROR: Sign in to confirm]',1,3,NULL);
CREATE TABLE "event" (
	event_type VARCHAR(19) NOT NULL, 
	source VARCHAR(6) DEFAULT 'USER' NOT NULL, 
	source_detail VARCHAR DEFAULT ('') NOT NULL, 
	old_value VARCHAR, 
	new_value VARCHAR, 
	id INTEGER NOT NULL, 
	media_id INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	CONSTRAINT event_pkc PRIMARY KEY (id), 
	CONSTRAINT fk_event_media_id_media FOREIGN KEY(media_id) REFERENCES media (id) ON DELETE CASCADE
);
CREATE TABLE filefolderinfo (
	type VARCHAR(7) NOT NULL, 
	name VARCHAR NOT NULL, 
	size INTEGER NOT NULL, 
	path VARCHAR NOT NULL, 
	is_trailer BOOLEAN NOT NULL, 
	modified DATETIME NOT NULL, 
	id INTEGER NOT NULL, 
	media_id INTEGER NOT NULL, 
	parent_id INTEGER, 
	CONSTRAINT filefolderinfo_pkc PRIMARY KEY (id), 
	CONSTRAINT fk_filefolderinfo_media_id_media FOREIGN KEY(media_id) REFERENCES media (id) ON DELETE CASCADE, 
	CONSTRAINT fk_filefolderinfo_parent_id_filefolderinfo FOREIGN KEY(parent_id) REFERENCES filefolderinfo (id)
);
CREATE TABLE "filter" (
	filter_by VARCHAR NOT NULL, 
	filter_condition VARCHAR(18) NOT NULL, 
	filter_value VARCHAR NOT NULL, 
	id INTEGER NOT NULL, 
	customfilter_id INTEGER, 
	CONSTRAINT filter_pkc PRIMARY KEY (id), 
	CONSTRAINT fk_filter_customfilter_id_customfilter FOREIGN KEY(customfilter_id) REFERENCES customfilter (id) ON DELETE CASCADE
);
INSERT INTO "filter" VALUES('is_movie','EQUALS','true',2,1);
INSERT INTO "filter" VALUES('is_movie','EQUALS','false',4,2);
INSERT INTO "filter" VALUES('has_downloads','EQUALS','true',5,3);
INSERT INTO "filter" VALUES('download_resolution','LESS_THAN','1080',6,3);
INSERT INTO "filter" VALUES('download_file_missing','EQUALS','true',7,4);
INSERT INTO "filter" VALUES('download_profile','EQUALS','1',8,5);
INSERT INTO "filter" VALUES('is_movie','EQUALS','true',60,6);
INSERT INTO "filter" VALUES('connection_id','EQUALS','2',100,9);
INSERT INTO "filter" VALUES('is_movie','EQUALS','true',101,10);
INSERT INTO "filter" VALUES('is_movie','EQUALS','false',102,10);
INSERT INTO "filter" VALUES('tags','CONTAINS','1',200,11);
INSERT INTO "filter" VALUES('is_movie','EQUALS','false',201,12);
CREATE TABLE "media" (
	connection_id INTEGER NOT NULL, 
	arr_id INTEGER NOT NULL, 
	is_movie BOOLEAN NOT NULL, 
	title VARCHAR NOT NULL, 
	year INTEGER NOT NULL, 
	language VARCHAR NOT NULL, 
	overview VARCHAR, 
	runtime INTEGER NOT NULL, 
	folder_path VARCHAR, 
	imdb_id VARCHAR, 
	txdb_id VARCHAR NOT NULL, 
	poster_url VARCHAR, 
	fanart_url VARCHAR, 
	poster_path VARCHAR, 
	fanart_path VARCHAR, 
	monitor BOOLEAN NOT NULL, 
	arr_monitored BOOLEAN NOT NULL, 
	id INTEGER NOT NULL, 
	added_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	downloaded_at DATETIME, 
	clean_title VARCHAR DEFAULT ('') NOT NULL, 
	studio VARCHAR DEFAULT ('') NOT NULL, 
	media_exists BOOLEAN DEFAULT 0 NOT NULL, 
	media_filename VARCHAR DEFAULT ('') NOT NULL, 
	title_slug VARCHAR DEFAULT ('') NOT NULL, 
	season_count INTEGER DEFAULT '0' NOT NULL, 
	plex_rating_key VARCHAR, 
	plex_section_key VARCHAR, 
	plex_connection_id INTEGER, 
	plex_trailer BOOLEAN, 
	tmdb_id INTEGER, 
	tvdb_id INTEGER, 
	last_videos_refresh DATETIME, 
	CONSTRAINT media_pkc PRIMARY KEY (id), 
	CONSTRAINT fk_media_plex_connection_id_connection FOREIGN KEY(plex_connection_id) REFERENCES connection (id) ON DELETE SET NULL, 
	CONSTRAINT fk_media_connection_id_connection FOREIGN KEY(connection_id) REFERENCES connection (id) ON DELETE CASCADE
);
INSERT INTO "media" VALUES(1,1,1,'Fixture Movie A',2024,'en',NULL,100,'/nonexistent/fixture/Fixture Movie A',NULL,'fx-1',NULL,NULL,NULL,NULL,0,1,1,'2026-08-21 00:00:00','2026-08-21 00:00:00',NULL,'fixture movie a','',0,'','fx-1',0,NULL,NULL,NULL,NULL,1,NULL,NULL);
INSERT INTO "media" VALUES(1,2,1,'Fixture Movie B',2024,'en',NULL,100,'/nonexistent/fixture/Fixture Movie B',NULL,'fx-2',NULL,NULL,NULL,NULL,1,1,2,'2026-08-21 00:00:00','2026-08-21 00:00:00',NULL,'fixture movie b','',0,'','fx-2',0,NULL,NULL,NULL,NULL,2,NULL,NULL);
INSERT INTO "media" VALUES(1,3,1,'Fixture Movie C',2024,'en',NULL,100,'/nonexistent/fixture/Fixture Movie C',NULL,'fx-3',NULL,NULL,NULL,NULL,1,1,3,'2026-08-21 00:00:00','2026-08-21 00:00:00',NULL,'fixture movie c','',0,'','fx-3',0,NULL,NULL,NULL,NULL,3,NULL,NULL);
INSERT INTO "media" VALUES(2,4,0,'Fixture Series D',2024,'en',NULL,100,'/nonexistent/fixture/Fixture Series D','fx-4','fx-4',NULL,NULL,NULL,NULL,1,1,4,'2026-08-21 00:00:00','2026-08-21 00:00:00',NULL,'fixture series d','',0,'','fx-2',3,NULL,NULL,NULL,NULL,1399,NULL,NULL);
CREATE TABLE media_tag (
	media_id INTEGER NOT NULL, 
	tag_id INTEGER NOT NULL, 
	CONSTRAINT media_tag_pkc PRIMARY KEY (media_id, tag_id), 
	CONSTRAINT fk_media_tag_media_id_media FOREIGN KEY(media_id) REFERENCES media (id) ON DELETE CASCADE, 
	CONSTRAINT fk_media_tag_tag_id_tag FOREIGN KEY(tag_id) REFERENCES tag (id) ON DELETE CASCADE
);
INSERT INTO "media_tag" VALUES(1,1);
CREATE TABLE mediavideo (
	video_id VARCHAR NOT NULL, 
	source VARCHAR(6) NOT NULL, 
	season INTEGER, 
	video_type VARCHAR NOT NULL, 
	sequence INTEGER NOT NULL, 
	language VARCHAR, 
	name VARCHAR NOT NULL, 
	official BOOLEAN NOT NULL, 
	published_at DATETIME, 
	added_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	id INTEGER NOT NULL, 
	media_id INTEGER NOT NULL, 
	CONSTRAINT mediavideo_pkc PRIMARY KEY (id), 
	CONSTRAINT fk_mediavideo_media_id_media FOREIGN KEY(media_id) REFERENCES media (id) ON DELETE CASCADE, 
	CONSTRAINT uq_mediavideo_media_video UNIQUE (media_id, video_id)
);
CREATE TABLE notificationchannel (
	name VARCHAR NOT NULL, 
	enabled BOOLEAN NOT NULL, 
	event_types JSON NOT NULL, 
	include_user_events BOOLEAN NOT NULL, 
	id INTEGER NOT NULL, 
	url VARCHAR NOT NULL, 
	added_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT notificationchannel_pkc PRIMARY KEY (id)
);
CREATE TABLE "pathmapping" (
	id INTEGER NOT NULL, 
	connection_id INTEGER, 
	path_from VARCHAR NOT NULL, 
	path_to VARCHAR NOT NULL, plex_section_key VARCHAR, 
	CONSTRAINT pathmapping_pkc PRIMARY KEY (id), 
	CONSTRAINT fk_pathmapping_connection_id_connection FOREIGN KEY(connection_id) REFERENCES connection (id) ON DELETE CASCADE
);
CREATE TABLE scheduledtaskconfig (
	task_key VARCHAR NOT NULL, 
	task_name VARCHAR NOT NULL, 
	interval_seconds FLOAT NOT NULL, 
	delay_seconds FLOAT NOT NULL, 
	id INTEGER NOT NULL, 
	CONSTRAINT scheduledtaskconfig_pkc PRIMARY KEY (id), 
	CONSTRAINT uq_scheduledtaskconfig_task_key UNIQUE (task_key)
);
INSERT INTO "scheduledtaskconfig" VALUES('api_refresh','Arr Data Refresh',3600.0,30.0,1);
INSERT INTO "scheduledtaskconfig" VALUES('update_check','Docker Update Check',86400.0,240.0,2);
INSERT INTO "scheduledtaskconfig" VALUES('scan_disk','Scan All Media Folders',3600.0,480.0,3);
INSERT INTO "scheduledtaskconfig" VALUES('download_trailers','Download Missing Trailers',3600.0,900.0,4);
INSERT INTO "scheduledtaskconfig" VALUES('image_refresh','Image Refresh',21600.0,720.0,5);
INSERT INTO "scheduledtaskconfig" VALUES('cleanup','Cleanup Task',86400.0,14400.0,6);
ANALYZE "sqlite_master";
INSERT INTO "sqlite_stat1" VALUES('media','ix_media_is_movie','3 3');
INSERT INTO "sqlite_stat1" VALUES('media','ix_media_title','3 1');
INSERT INTO "sqlite_stat1" VALUES('media','ix_media_clean_title','3 1');
INSERT INTO "sqlite_stat1" VALUES('media','ix_media_connection_id','3 3');
INSERT INTO "sqlite_stat1" VALUES('media','ix_media_tmdb_id','3 1');
INSERT INTO "sqlite_stat1" VALUES('media','ix_media_language','3 3');
INSERT INTO "sqlite_stat1" VALUES('media','ix_media_arr_id','3 1');
INSERT INTO "sqlite_stat1" VALUES('media','ix_media_txdb_id','3 1');
INSERT INTO "sqlite_stat1" VALUES('media','ix_media_tvdb_id','3 3');
INSERT INTO "sqlite_stat1" VALUES('media','ix_media_title_slug','3 1');
INSERT INTO "sqlite_stat1" VALUES('media','ix_media_year','3 3');
INSERT INTO "sqlite_stat1" VALUES('media','ix_media_imdb_id','3 3');
INSERT INTO "sqlite_stat1" VALUES('trailerprofile','sqlite_autoindex_trailerprofile_1','3 1');
INSERT INTO "sqlite_stat1" VALUES('connection',NULL,'1');
INSERT INTO "sqlite_stat1" VALUES('downloadattempt','ix_downloadattempt_profile_id','1 1');
INSERT INTO "sqlite_stat1" VALUES('downloadattempt','ix_downloadattempt_media_id','1 1');
INSERT INTO "sqlite_stat1" VALUES('downloadattempt','sqlite_autoindex_downloadattempt_1','1 1 1 1');
INSERT INTO "sqlite_stat1" VALUES('startuppass','sqlite_autoindex_startuppass_1','2 1');
INSERT INTO "sqlite_stat1" VALUES('customfilter',NULL,'6');
INSERT INTO "sqlite_stat1" VALUES('filter',NULL,'7');
INSERT INTO "sqlite_stat1" VALUES('download','ix_download_media_id','6 2');
INSERT INTO "sqlite_stat1" VALUES('download','ix_download_video_type','6 3');
INSERT INTO "sqlite_stat1" VALUES('scheduledtaskconfig','sqlite_autoindex_scheduledtaskconfig_1','6 1');
INSERT INTO "sqlite_stat1" VALUES('alembic_version','sqlite_autoindex_alembic_version_1','1 1');
CREATE TABLE startuppass (
	name VARCHAR NOT NULL, 
	completed_at DATETIME NOT NULL, 
	app_version VARCHAR NOT NULL, 
	CONSTRAINT startuppass_pkc PRIMARY KEY (name)
);
INSERT INTO "startuppass" VALUES('attribute-downloads-v0.9.9','2026-08-21 00:00:00','v0.11.3');
INSERT INTO "startuppass" VALUES('full-scan-before-downloads-v0.10','2026-08-21 00:00:00','v0.11.3');
CREATE TABLE tag (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	name VARCHAR(50) NOT NULL, 
	name_key VARCHAR NOT NULL, 
	added_at DATETIME NOT NULL, 
	CONSTRAINT uq_tag_name_key UNIQUE (name_key)
);
INSERT INTO "tag" VALUES(1,'Reviewed','reviewed','2026-12-04 00:00:00');
CREATE TABLE "trailerprofile" (
	enabled BOOLEAN NOT NULL, 
	file_format VARCHAR NOT NULL, 
	file_name VARCHAR NOT NULL, 
	folder_enabled BOOLEAN NOT NULL, 
	folder_name VARCHAR NOT NULL, 
	audio_format VARCHAR NOT NULL, 
	audio_volume_level INTEGER NOT NULL, 
	video_resolution INTEGER NOT NULL, 
	video_format VARCHAR NOT NULL, 
	subtitles_enabled BOOLEAN NOT NULL, 
	subtitles_format VARCHAR NOT NULL, 
	subtitles_language VARCHAR NOT NULL, 
	embed_metadata BOOLEAN NOT NULL, 
	exclude_words VARCHAR NOT NULL, 
	include_words VARCHAR NOT NULL, 
	min_duration INTEGER NOT NULL, 
	max_duration INTEGER NOT NULL, 
	remove_silence BOOLEAN NOT NULL, 
	search_query VARCHAR NOT NULL, 
	id INTEGER NOT NULL, 
	customfilter_id INTEGER, 
	always_search BOOLEAN DEFAULT '0' NOT NULL, 
	priority INTEGER DEFAULT '0' NOT NULL, 
	ytdlp_extra_options VARCHAR DEFAULT ('') NOT NULL, 
	custom_folder VARCHAR NOT NULL, 
	notify_plex BOOLEAN NOT NULL, 
	retry_count INTEGER DEFAULT '2' NOT NULL, 
	skip_if_plex_trailer BOOLEAN DEFAULT '0' NOT NULL, 
	skip_if_plex_trailer_resolution INTEGER DEFAULT '1080' NOT NULL, 
	uploader_ids VARCHAR DEFAULT ('') NOT NULL, subtitles_auto_generated BOOLEAN DEFAULT '0' NOT NULL, language VARCHAR DEFAULT '' NOT NULL, upgrade_to_tmdb BOOLEAN DEFAULT '0' NOT NULL, delete_replaced_trailer BOOLEAN DEFAULT '1' NOT NULL, replace_unknown_videos BOOLEAN DEFAULT '0' NOT NULL, video_type VARCHAR DEFAULT 'trailer' NOT NULL, search_youtube BOOLEAN DEFAULT '1' NOT NULL, 
	CONSTRAINT trailerprofile_pkc PRIMARY KEY (id), 
	CONSTRAINT fk_trailerprofile_customfilter_id_customfilter FOREIGN KEY(customfilter_id) REFERENCES customfilter (id) ON DELETE CASCADE, 
	CONSTRAINT uq_trailerprofile_customfilter_id UNIQUE (customfilter_id)
);
INSERT INTO "trailerprofile" VALUES(1,'mkv','{title} ({year})-trailer.{ext}',0,'Trailers','opus',100,1080,'vp9',0,'srt','en',1,'','',30,600,0,'{title} {year} {is_movie} trailer',1,1,0,0,'','{media_folder}',0,2,0,1080,'',0,'',0,1,0,'trailer',1);
INSERT INTO "trailerprofile" VALUES(1,'mkv','{title} ({year})-trailer.{ext}',1,'Trailers','opus',100,1080,'vp9',0,'srt','en',1,'','',30,600,0,'{title} {year} {is_movie} trailer',2,2,0,0,'','{media_folder}',0,2,0,1080,'',0,'',0,1,0,'trailer',1);
INSERT INTO "trailerprofile" VALUES(1,'mkv','{title} ({year})-trailer.{ext}',1,'Featurettes','opus',100,1080,'vp9',0,'srt','en',1,'trailer','featurette',30,1200,0,'{title} {year} featurette',3,6,1,5,'','{media_folder}',0,2,0,1080,'',0,'',0,1,0,'trailer',1);
INSERT INTO "trailerprofile" VALUES(1,'mkv','{title} ({year})-trailer.{ext}',0,'Trailers','opus',100,1080,'vp9',0,'srt','en',1,'','',30,600,0,'{title} {year} {is_movie} trailer',4,7,0,4,'','{media_folder}',0,2,0,1080,'',0,'',0,1,0,'trailer',1);
INSERT INTO "trailerprofile" VALUES(1,'mkv','{title} ({year})-trailer.{ext}',0,'Trailers','opus',100,1080,'vp9',0,'srt','en',1,'','',30,600,0,'{title} {year} {is_movie} trailer',5,8,0,5,'','{media_folder}',0,2,0,1080,'',0,'',0,1,0,'featurette',0);
INSERT INTO "trailerprofile" VALUES(0,'mkv','{title} ({year})-trailer.{ext}',0,'Trailers','opus',100,1080,'vp9',0,'srt','en',1,'','',30,600,0,'{title} {year} {is_movie} trailer',6,9,0,6,'','{media_folder}',0,2,0,1080,'',0,'',0,1,0,'trailer',1);
INSERT INTO "trailerprofile" VALUES(1,'mkv','{title} ({year})-trailer.{ext}',0,'Trailers','opus',100,1080,'vp9',0,'srt','en',1,'','',30,600,0,'{title} {year} {is_movie} trailer',7,10,0,7,'','{media_folder}',0,2,0,1080,'',0,'',0,1,0,'trailer',1);
CREATE INDEX ix_event_created_at ON event (created_at);
CREATE INDEX ix_event_source ON event (source);
CREATE INDEX ix_event_source_detail ON event (source_detail);
CREATE INDEX ix_event_event_type ON event (event_type);
CREATE INDEX ix_event_media_id ON event (media_id);
CREATE INDEX ix_downloadattempt_media_id ON downloadattempt (media_id);
CREATE INDEX ix_downloadattempt_profile_id ON downloadattempt (profile_id);
CREATE UNIQUE INDEX ix_notificationchannel_name ON notificationchannel (name);
CREATE INDEX ix_mediavideo_media_id ON mediavideo (media_id);
CREATE INDEX ix_mediavideo_season ON mediavideo (season);
CREATE INDEX ix_mediavideo_source ON mediavideo (source);
CREATE INDEX ix_mediavideo_video_type ON mediavideo (video_type);
CREATE INDEX ix_download_video_type ON download (video_type);
CREATE INDEX ix_media_imdb_id ON media (imdb_id);
CREATE INDEX ix_media_year ON media (year);
CREATE INDEX ix_media_title_slug ON media (title_slug);
CREATE INDEX ix_media_tvdb_id ON media (tvdb_id);
CREATE INDEX ix_media_txdb_id ON media (txdb_id);
CREATE INDEX ix_media_arr_id ON media (arr_id);
CREATE INDEX ix_media_language ON media (language);
CREATE INDEX ix_media_tmdb_id ON media (tmdb_id);
CREATE INDEX ix_media_connection_id ON media (connection_id);
CREATE INDEX ix_media_clean_title ON media (clean_title);
CREATE INDEX ix_media_title ON media (title);
CREATE INDEX ix_media_is_movie ON media (is_movie);
CREATE INDEX ix_download_media_id ON download (media_id);
CREATE INDEX ix_filefolderinfo_media_id ON filefolderinfo (media_id);
CREATE INDEX ix_filefolderinfo_parent_id ON filefolderinfo (parent_id);
CREATE INDEX ix_download_path ON download (path);
CREATE INDEX ix_media_tag_tag_id ON media_tag (tag_id);
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('tag',1);
COMMIT;
